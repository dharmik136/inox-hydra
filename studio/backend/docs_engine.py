"""
Offline Documentation Engine: SQLite FTS5 Full-Text Search (Day 09)
===================================================================
Provides zero-latency, sub-15ms full-text documentation search directly
from local embedded markdown files via SQLite FTS5 virtual tables.

Guarantees:
1. Zero Network Egress: Operates 100% offline with zero external cloud calls.
2. BM25 Relevance: Uses SQLite native FTS5 ranking and snippet generation.
3. Zero Em-Dashes: Strict enforcement across all indexed text and docstrings.
"""

import hashlib
import logging
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional

logger = logging.getLogger("studio.docs")

try:
    from .database import get_db
except ImportError:
    from database import get_db

try:
    from .paths import get_docs_dir
except ImportError:
    from paths import get_docs_dir

DOCS_DIR = get_docs_dir()
MAX_DOCS_INDEX_FILE_SIZE = 2 * 1024 * 1024  # 2MB per document file
MAX_DOCS_SEARCH_QUERY_LENGTH = 300

# Words are stemmed, so "folds" and "folding" find "fold", and "folder" does
# not, because it stems to itself. See search_docs_fts for why this replaced
# prefix matching on every word. Accents are removed the way universal
# search removes them (remove_diacritics 2 also folds letters with more than
# one mark, which the default 1 kept), so the help and the rest of the
# palette agree on what a folded word is.
DOCS_TOKENIZER = "porter unicode61 remove_diacritics 2"


# The signature of the corpus the live index was built from.
#
# init_docs_search_index is imported into app.py and never called from it, and
# the only other call sites are inside search_docs_fts, guarded by "the table
# does not exist". So the index was built exactly once, on the first search ever
# run against a given database, and never again. Editing a playbook, adding a
# document or deleting one changed nothing that search could see, for the life
# of that database.
#
# paths.py states the opposite in as many words: a source checkout is
# authoritative "so editing docs/ during development takes effect immediately
# without a repackaging step". That was true for opening a document, which reads
# from disk, and false for finding one.
#
# It matters more now that every hit is a destination. A stale index can return
# a section of a file that has since been renamed, and the reader follows it to
# a 404 rather than to a slightly old snippet.
#
# The index lives in each creator profile's own database, so the signature
# names the database too. Without it, the profile active at start-up was
# indexed and every other profile kept whatever index it had last been given.
_index_signature = None


def _database_of(conn: sqlite3.Connection) -> str:
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        return os.path.abspath(row[2]) if row and row[2] else ""
    except sqlite3.Error:
        return ""


# The stat of the corpus the last content hash was taken from, so an unchanged
# directory costs 38 stat calls instead of reading 450KB.
_stat_gate = None


def corpus_stat(docs_dir: Optional[str] = None):
    """
    Path, size and modification time of every markdown file. No content.

    This is the gate, not the answer. It is here to say "nothing has been
    touched", which is true on almost every call, and it costs about a
    millisecond because it opens nothing.
    """
    target_dir = docs_dir or DOCS_DIR
    if not os.path.isdir(target_dir):
        return ()
    entries = []
    for root, _, files in os.walk(target_dir):
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            path = os.path.join(root, name)
            try:
                stat = os.stat(path)
            except OSError:
                continue
            rel = os.path.relpath(path, target_dir).replace(os.sep, "/")
            entries.append((rel, stat.st_size, stat.st_mtime_ns))
    return tuple(sorted(entries))


def corpus_signature(docs_dir: Optional[str] = None):
    """
    A fingerprint of the documentation directory, taken from its contents.

    The first version used path, size and modification time alone, which is the
    cheap answer and not a correct one: Windows stamps a write with the system
    clock tick, so two same length writes inside one tick share an mtime and the
    fingerprint does not move. So the content decides, with one sha256 over
    every markdown file.

    The content hash costs 22ms for 38 files and 450KB, almost all of it per
    file open overhead. Run on every search that was not free: an existing
    budget guard for the FTS5 query, which allows 50ms, started reporting 104ms.
    Making a search four times slower to notice an edit nobody made is a bad
    trade, and one nobody would have measured without that guard.

    So it is gated. An unchanged stat means an unchanged corpus and the cached
    hash stands; a changed stat is what triggers the read. The residual hole is
    narrow and worth naming: an edit that preserves byte length AND lands in the
    same filesystem timestamp tick as the previous check is not seen. A person
    saving a file never does that, because the tick has passed; only a program
    rewriting the same file within milliseconds can, which is what the test for
    this had to do on purpose.
    """
    global _stat_gate
    target_dir = docs_dir or DOCS_DIR
    if not os.path.isdir(target_dir):
        return ""

    stat = corpus_stat(target_dir)
    cached = _stat_gate
    if cached is not None and cached[0] == os.path.abspath(target_dir) and cached[1] == stat:
        return cached[2]

    digest = hashlib.sha256()
    for rel, _size, _mtime in stat:
        path = os.path.join(target_dir, *rel.split("/"))
        digest.update(rel.encode("utf-8", "replace"))
        try:
            with open(path, "rb") as handle:
                digest.update(handle.read(MAX_DOCS_INDEX_FILE_SIZE))
        except OSError:
            # A file that cannot be read is part of the state too: it
            # reappearing is a change, so it is stamped rather than skipped.
            digest.update(b"<unreadable>")

    hashed = digest.hexdigest()
    _stat_gate = (os.path.abspath(target_dir), stat, hashed)
    return hashed


def init_docs_search_index(conn: Optional[sqlite3.Connection] = None, docs_dir: Optional[str] = None) -> int:
    """
    Initializes and refreshes the SQLite FTS5 virtual table for offline documentation.
    Scans all .md files in docs_dir and inserts section records with em-dash sanitization.
    """
    target_dir = docs_dir or DOCS_DIR
    if not os.path.exists(target_dir):
        return 0

    should_close = False
    if conn is None:
        conn = get_db()
        should_close = True

    em_dash = chr(0x2014)
    en_dash = chr(0x2013)

    try:
        cur = conn.cursor()

        # A table left over from an older schema is rebuilt rather than reused.
        #
        # CREATE VIRTUAL TABLE IF NOT EXISTS does nothing when a table of that
        # name exists, whatever its columns are. With a stale three-vs-four
        # column table the DELETE below still succeeded and every INSERT then
        # raised a column count error, which the per-file handler swallowed.
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='docs_index'")
        if cur.fetchone():
            try:
                existing = {row[1] for row in cur.execute("PRAGMA table_info(docs_index)").fetchall()}
            except Exception:
                existing = set()
            # The tokenizer is part of the index too. An index built before
            # stemming was added answers "folds" with nothing and has to be
            # rebuilt, not reused, and nothing about its columns says so.
            definition = cur.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='docs_index'"
            ).fetchone()
            stemmed = bool(definition and DOCS_TOKENIZER in str(definition[0]).lower())
            if not {"filename", "section", "content"}.issubset(existing) or not stemmed:
                cur.execute("DROP TABLE IF EXISTS docs_index")

        cur.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS docs_index "
            f"USING fts5(filename, section, content, tokenize='{DOCS_TOKENIZER}')"
        )
        cur.execute("DELETE FROM docs_index")

        indexed_count = 0
        # Counted so a total failure can be told apart from a docs directory
        # that genuinely has nothing in it.
        markdown_seen = 0
        failed_files = []
        for root, _, files in os.walk(target_dir):
            for f in files:
                if f.endswith(".md"):
                    markdown_seen += 1
                    file_path = os.path.join(root, f)
                    try:
                        # Defensive check: skip unusually huge files
                        if os.path.getsize(file_path) > MAX_DOCS_INDEX_FILE_SIZE:
                            continue

                        with open(file_path, "r", encoding="utf-8", errors="replace") as doc_file:
                            content = doc_file.read(MAX_DOCS_INDEX_FILE_SIZE)

                        # Split document into logical sections by Markdown headers
                        sections = re.split(r'\n(?=#{1,3}\s+)', content)
                        # Stored with forward slashes on every platform. relpath
                        # returns backslashes on Windows, which the interface was
                        # showing to the reader verbatim, and a document id derived
                        # from it would differ between operating systems.
                        rel_path = os.path.relpath(file_path, target_dir).replace(os.sep, "/")

                        for sec in sections:
                            sec_lines = sec.strip().splitlines()
                            if not sec_lines:
                                continue
                            first_line = sec_lines[0]
                            sec_title = re.sub(r'^#{1,3}\s+', '', first_line).strip()
                            if not sec_title:
                                sec_title = f.replace(".md", "").replace("_", " ").title()

                            # Sanitize em-dashes dynamically before indexing
                            clean_title = sec_title.replace(em_dash, " -- ").replace(en_dash, "-")
                            clean_sec = sec.replace(em_dash, " -- ").replace(en_dash, "-")

                            cur.execute(
                                "INSERT INTO docs_index (filename, section, content) VALUES (?, ?, ?)",
                                (rel_path, clean_title, clean_sec)
                            )
                            indexed_count += 1
                    except Exception as file_error:
                        # Recorded rather than merely skipped. This handler sits
                        # inside the outer guard, so it used to eat the very
                        # failures the rollback below exists to catch.
                        failed_files.append((f, str(file_error)))
                        continue

        # Refuse to commit an empty index when there were files to index.
        #
        # DELETE has already run at this point, so committing zero rows
        # replaces a working index with nothing, returns 0 and raises no
        # exception. Every search then returns nothing, for good, and the only
        # signal is that the docs tab looks broken.
        if indexed_count == 0 and markdown_seen > 0:
            conn.rollback()
            logger.error(
                "Refusing to publish an empty documentation index: %d markdown "
                "files were found and none could be indexed. First failures: %s",
                markdown_seen, failed_files[:3],
            )
            return 0

        if failed_files:
            logger.warning(
                "Documentation index built with %d of %d files failing: %s",
                len(failed_files), markdown_seen, failed_files[:3],
            )

        conn.commit()
        # Recorded here and nowhere else, so a rebuild that rolled back above
        # leaves the previous signature in place and the next search tries
        # again rather than trusting an index that was never written.
        global _index_signature
        _index_signature = (_database_of(conn), os.path.abspath(target_dir), corpus_signature(target_dir))
        return indexed_count
    except Exception:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        if should_close and conn:
            try:
                conn.close()
            except Exception:
                pass


def search_docs_fts(query: Any, limit: int = 10, conn: Optional[sqlite3.Connection] = None,
                    skip_files: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """
    Executes a sub-millisecond BM25 full-text search against the docs_index virtual table.
    Returns matched snippets with <mark> keyword highlights.

    skip_files names documents left out in the query itself, not after it:
    hidden_document_paths(). Maintainer documents outnumber the help, so
    dropping them from a page afterwards left "architecture" with no help hit.
    """
    skipped = sorted(set(skip_files or []))
    if query is None or not isinstance(query, str):
        return []

    # Letters are letters in any alphabet. This kept ASCII only, so "Émile"
    # was searched as "mile" and the palette offered whatever mentioned a
    # mile. The index's unicode61 tokenizer already folds case and accents.
    clean_q = re.sub(r'[^\w\s]', ' ', query).strip()[:MAX_DOCS_SEARCH_QUERY_LENGTH]
    if not clean_q:
        return []

    try:
        bounded_limit = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        bounded_limit = 10

    # Whole words first, then a half-typed last word.
    #
    # Every word used to be a prefix, '"fold"*', so "fold" matched "folder"
    # and "folders" too: 12 of the top 20 help hits for it were about folders,
    # none about the fold. "key" found "keyframes". Prefix matching exists for
    # one reason, which is that the Docs search runs as you type, and a word
    # still being typed ("extens", "sched") matches nothing whole.
    #
    # So the words are matched whole, stemmed by the index so plurals and
    # endings still count. Only if that leaves room is a second pass run with
    # the LAST word as a prefix, because that is the only word that can still
    # be half typed, and what it adds is ranked after every whole-word hit.
    tokens = clean_q.split()
    whole_query = " ".join(f'"{t}"' for t in tokens)
    prefix_query = " ".join([f'"{t}"' for t in tokens[:-1]] + [f'"{tokens[-1]}"*'])

    should_close = False
    if conn is None:
        conn = get_db()
        should_close = True

    try:
        cur = conn.cursor()
        # Rebuild when the table is missing, and also when the documents have
        # changed since it was built. The second half is the one that was
        # absent: without it the index is a snapshot of whatever the corpus
        # looked like the first time anyone searched.
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='docs_index'")
        if not cur.fetchone():
            init_docs_search_index(conn)
        elif _index_signature != (_database_of(conn), os.path.abspath(DOCS_DIR), corpus_signature()):
            init_docs_search_index(conn)

        def run(match_query, how, exclude):
            rows = cur.execute("""
            SELECT rowid, filename, section,
                   snippet(docs_index, 2, '<mark>', '</mark>', '...', 25) AS snippet, rank
            FROM docs_index
            WHERE docs_index MATCH ?""" + (f" AND filename NOT IN ({','.join('?' * len(skipped))})" if skipped else "") + """
            ORDER BY rank
            LIMIT ?
            """, (match_query, *skipped, bounded_limit + len(exclude))).fetchall()
            found = []
            for r in rows:
                if r[0] in exclude:
                    continue
                exclude.add(r[0])
                found.append({
                    "filename": str(r[1]).replace("\\", "/"),
                    "section": r[2],
                    "snippet": r[3],
                    "relevance_rank": float(r[4]),
                    # Whether the hit matched whole words or only the start of
                    # a half-typed last word. Callers that regroup results
                    # keep this order within each group.
                    "match": how,
                })
            return found

        seen = set()
        results = run(whole_query, "word", seen)[:bounded_limit]
        if len(results) < bounded_limit:
            results += run(prefix_query, "prefix", seen)[: bounded_limit - len(results)]
        return results
    except Exception:
        # Fallback to basic LIKE query if FTS5 syntax fails
        try:
            cur.execute("""
            SELECT filename, section, substr(content, 1, 160) AS snippet, 0.0 AS rank
            FROM docs_index
            WHERE content LIKE ? OR section LIKE ?
            LIMIT ?
            """, (f"%{clean_q}%", f"%{clean_q}%", bounded_limit))
            rows = cur.fetchall()
            return [
                {
                    "filename": str(r[0]).replace("\\", "/"),
                    "section": r[1],
                    "snippet": r[2] + "...",
                    "relevance_rank": float(r[3])
                }
                for r in rows
            ]
        except Exception:
            return []
    finally:
        if should_close and conn:
            try:
                conn.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# The document registry
# ---------------------------------------------------------------------------
# The search index covers every markdown file under the docs directory, 38 of
# them, and the product exposed 7. So a search could match a section of
# DATA_ARCHITECTURE.md, return a real snippet, and have nowhere to send the
# reader: the hit existed, the document had no route, and the interface simply
# did not offer it. Four fifths of what the search can find was unreachable by
# construction, which is also why the result list was not clickable.
#
# This gives every indexed file an id. Resolution is a dictionary lookup against
# a table built by walking the directory here, so an incoming request never
# contributes a path segment and traversal is not something that has to be
# defended a second time.

DOC_EXCERPT_LENGTH = 220

_FOLDER_LABELS = {
    "": "Reference",
    "modules": "Module Manuals",
}


def document_slug(rel_path):
    """
    A stable id for a documentation file, derived from its path.

    Lowercased, with the separators and the extension folded away, so
    modules/05_ANALYTICS.md becomes modules-05_analytics. The character class is
    the one the API sanitizer permits, so a slug survives a round trip through a
    URL unchanged rather than being silently rewritten into a 404.
    """
    stem = str(rel_path or "").replace("\\", "/")
    if stem.lower().endswith(".md"):
        stem = stem[:-3]
    slug = re.sub(r"[^a-z0-9_]+", "-", stem.lower())
    return re.sub(r"-{2,}", "-", slug).strip("-")


def is_rule(line):
    """A horizontal rule: three or more of one rule character, and nothing else."""
    bare = str(line or "").replace(" ", "").replace("\t", "")
    return len(bare) >= 3 and bare in (
        "-" * len(bare), "*" * len(bare), "_" * len(bare),
    )


def _folder_label(rel_path):
    folder = os.path.dirname(rel_path)
    if folder in _FOLDER_LABELS:
        return _FOLDER_LABELS[folder]
    return folder.replace("_", " ").replace("/", " / ").title()


def _describe_document(path, rel_path):
    """
    Title, opening line and length, read from the file itself.

    Nothing here is generated. The title is the document's own first level one
    heading and falls back to its filename; the excerpt is its own first line of
    prose. A document with neither gets an empty excerpt rather than a sentence
    the studio made up about it.
    """
    em_dash = chr(0x2014)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            content = handle.read(MAX_DOCS_INDEX_FILE_SIZE)
    except OSError:
        return None

    title = None
    excerpt = ""
    # A list item is a fallback rather than a first choice. Two files open on a
    # checklist, and taking that line verbatim put "- [x] Configured ..." in the
    # sidebar, marker and all. A prose line is what an opening line means; the
    # item is only used when the document has no paragraph at all, and then its
    # marker comes off.
    fallback = ""
    in_fence = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        if title is None and stripped.startswith("# "):
            title = stripped[2:].strip()
            continue
        if excerpt or stripped.startswith("#") or stripped.startswith(">"):
            continue
        if stripped.startswith("|") or is_rule(stripped):
            continue
        item = re.match(r"^(?:[-*+]|\d{1,9}[.)])\s+(.*)$", stripped)
        if item:
            if not fallback:
                fallback = re.sub(r"^\[[ xX]\]\s*", "", item.group(1)).strip()
            continue
        excerpt = stripped

    if not excerpt:
        excerpt = fallback
    if title is None:
        title = os.path.basename(rel_path)[:-3].replace("_", " ").title()

    return {
        "id": document_slug(rel_path),
        "path": rel_path,
        "title": title.replace(em_dash, " -- "),
        "excerpt": excerpt[:DOC_EXCERPT_LENGTH].replace(em_dash, " -- "),
        "folder": _folder_label(rel_path),
        "section": section_for_path(rel_path),
        "words": len(re.findall(r"[^\s]+", content)),
    }


def document_library(docs_dir=None):
    """
    Every markdown file the search index covers, in a form the interface can
    open. Sorted by folder then path so the listing is stable between calls.
    """
    target_dir = docs_dir or DOCS_DIR
    if not os.path.isdir(target_dir):
        return []

    # Every search lists the library to name its hits, and describing 78
    # files took 16 ms of each one. Kept until a file's size or time moves,
    # the same gate corpus_signature uses.
    key = (os.path.abspath(target_dir), corpus_stat(target_dir))
    cached = _library_cache.get(key[0])
    if cached and cached[0] == key[1]:
        return [dict(entry) for entry in cached[1]]

    entries = []
    seen = set()
    for root, _, files in os.walk(target_dir):
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            path = os.path.join(root, name)
            rel_path = os.path.relpath(path, target_dir).replace(os.sep, "/")
            described = _describe_document(path, rel_path)
            if described is None:
                continue
            # Two paths cannot collapse onto one id without one of them becoming
            # unreachable, which is the bug this table exists to remove.
            if described["id"] in seen:
                described["id"] = document_slug(rel_path + "-" + str(len(entries)))
            seen.add(described["id"])
            entries.append(described)

    entries.sort(key=lambda entry: (entry["folder"], entry["path"]))
    _library_cache[key[0]] = (key[1], [dict(entry) for entry in entries])
    return entries


_library_cache: Dict[str, Any] = {}


# ---------------------------------------------------------------------------
# The help sections
# ---------------------------------------------------------------------------
# Documents were grouped by the folder they sit in, which produced "Reference",
# "Prudent Handoff" and "Builder Feedback" as the top level of a help centre.
# Those are facts about the filesystem. Somebody looking for how to connect a
# model, or what leaves this machine, has no reason to guess that the answer is
# filed under a directory named after a handoff process.
#
# So the grouping is by what a reader came to do. It is a written table rather
# than keyword matching on titles, for the same reason template provenance is
# recorded rather than inferred: a guess that is right most of the time files
# the rest somewhere wrong and nothing says which. Every indexed file must
# appear here exactly once, and tests/test_docs_library.py fails on a document
# that is missing, listed twice, or listed but absent from disk. A new file is
# a deliberate decision about where it belongs, not a silent fall through into
# whichever bucket happened to be last.

HELP_SECTIONS = [
    # ---- Help: written for the person using the studio -----------------
    #
    # Every article under docs/help was drafted from a brief written by a
    # researcher who walked the interface and the routes behind it, then had
    # every claim checked against the code by a separate reviewer told to
    # assume each sentence was wrong. 127 corrections came out of that pass.
    {
        "id": "start",
        "title": "Get started",
        "blurb": "Start the studio, see what a fresh install looks like, and find your way around the rail.",
        "paths": [
            "help/open-the-studio-for-the-first-time.md",
            "help/set-up-the-studio-from-your-linkedin.md",
            "help/what-to-do-today.md",
            "help/answer-the-people-waiting-on-a-reply.md",
            "help/use-the-command-palette.md",
            "help/search-the-help-in-docs.md",
            "help/stop-the-studio-and-use-the-tray-icon.md",
            "help/put-the-studio-on-your-desktop.md",
        ],
    },
    {
        "id": "write",
        "title": "Write and publish",
        "blurb": "Write a post, try a new opening, check it before posting, and record, queue or send it.",
        "paths": [
            # From your record (cycle 4, track 7): what to write about, before writing it.
            "help/find-what-to-write-from-your-own-record.md",
            "help/start-a-new-post-or-find-an-earlier-one.md",
            "help/write-format-and-save-a-post.md",
            "help/try-a-different-opening-line.md",
            "help/check-a-draft-before-you-post.md",
            "help/publish-queue-or-send-to-linkedin.md",
            "help/how-the-queue-works.md",
            "help/send-a-post-idea-from-telegram.md",
            # The owner's five-minute check of the bot on the real service (2.11.0).
            "help/test-your-telegram-bot.md",
            "strategy_playbook.md",
        ],
    },
    {
        "id": "audience",
        "title": "Leads and analytics",
        "blurb": "Install the browser extension, review the people who engaged, and read your own numbers.",
        "paths": [
            "help/install-the-browser-extension.md",
            "help/after-an-update-reload-the-extension.md",
            "help/check-the-bridge-is-reading.md",
            "help/review-leads-and-draft-a-message.md",
            "help/see-who-keeps-coming-back.md",
            "help/see-what-worked-and-where-your-attention-goes.md",
            "help/read-your-analytics.md",
            # LinkedIn's own analytics export, the exact figures (cycle 4, item 28).
            "help/import-linkedins-analytics-export.md",
        ],
    },
    {
        "id": "ai",
        "title": "Bring your own AI",
        "blurb": "Connect an AI provider, run an instruction on your draft, set up your Brand and Settings and their grounding sources, and add images.",
        "paths": [
            "help/connect-your-own-ai-provider.md",
            "help/run-an-instruction-on-your-draft.md",
            "help/set-up-brand-studio.md",
            "help/add-a-grounding-source.md",
            "help/add-images-to-your-media-library.md",
        ],
    },
    {
        "id": "data",
        "title": "Your data and privacy",
        "blurb": "What stays on this machine, what can leave it, your LinkedIn session, and backups.",
        "paths": [
            "help/what-leaves-this-machine.md",
            # The published privacy policy, the same text that is served at
            # the public address the browser stores require, so a creator can
            # read it here rather than taking the store's word for it.
            "PRIVACY_POLICY.md",
            # LinkedIn's own words on third-party tools, quoted verbatim and
            # dated, with where each feature stands beside them (cycle 4).
            "help/where-each-feature-stands-with-linkedins-terms.md",
            "help/keep-each-creator-separate-and-enter-a-licence.md",
            "help/connect-your-linkedin-session.md",
            "help/back-up-restore-and-export.md",
            "help/choose-what-the-studio-keeps.md",
            "help/check-your-version-and-update-the-studio.md",
            "help/remove-the-studio-from-this-computer.md",
        ],
    },
    {
        "id": "troubleshooting",
        "title": "Fix a problem",
        "blurb": "The studio will not open, a list is empty, or an error message needs explaining.",
        "paths": [
            "help/the-studio-will-not-open.md",
            # Help for a creator: the portable build's InoxHydra-CLI.bat is
            # how backup and restore run when the studio will not start, and
            # two articles link here. Filed under maintainers, it was left out
            # of the help a creator is shown.
            "help/command-line-tool-reference.md",
            "help/why-is-my-lead-list-empty.md",
            "help/why-is-my-analytics-chart-empty.md",
            "help/why-does-the-audit-say-blocked.md",
        ],
    },
    # ---- For maintainers: current, and checked against the code ----------
    {
        "id": "maintainers",
        "title": "For maintainers",
        "blurb": "How the studio is built: data, architecture, the API, the desktop shell, packaging, and the rules the interface is held to.",
        "paths": [
            "help/turn-on-devtools.md",
            "DATA_ARCHITECTURE.md",
            "ARCHITECTURE.md",
            "API_REFERENCE.md",
            "BYO_AI_ARCHITECTURE.md",
            "DESKTOP_SHELL.md",
            "FIRST_RUN.md",
            "PACKAGING_AND_MAINTENANCE_MASTER_PLAN.md",
            "DEEP_QA_BRIEF.md",
            "quality/QUALITY_CYCLE_2026-10_PRD.md",
            "quality/BUG_REGISTER_2026-10.md",
            "quality/CYCLE2_2026-10_PRD.md",
            "quality/CYCLE3_2026-10_PRD.md",
            "quality/CYCLE3_REGISTER.md",
            "quality/CYCLE4_2026-10_PRD.md",
            "quality/CYCLE4_REGISTER.md",
            # Cycle 5: launch hardening (December 2026). The PRD, and one record
            # per track.
            "quality/CYCLE5_2026-12_PRD.md",
            "quality/CYCLE5_REGISTER.md",
            "quality/cycle5/track-a-the-mark.md",
            "quality/cycle5/track-b-honest-numbers.md",
            "quality/cycle5/track-c-send-to-linkedin.md",
            "quality/cycle4/t1-bridge.md",
            # Track 1, phase 2: one bridge per browser, and no reload by hand.
            "quality/cycle4/t1-phase2.md",
            "quality/cycle4/t5-derive.md",
            # 2.10.1: three readers on LinkedIn's 2026 pages, from the owner's own.
            "quality/cycle4/readers-2026.md",
            "quality/cycle4/t7-ideas.md",
            "quality/cycle4/t7-phase2.md",
            "quality/cycle4/t3-honesty.md",
            "quality/cycle4/t6-posture.md",
            "quality/cycle4/t4-sections.md",
            "quality/cycle4/t2-show.md",
            "quality/cycle4/t4-phase-b.md",
            # 2.10.1, track 6: the real analytics export, and the phone
            # against the real Telegram.
            "quality/cycle4/export-2026.md",
            # 2.10.2: network reading retired, LinkedIn's 2026 site having left it nothing to read.
            "quality/cycle4/retire-network-reading.md",
            # The Telegram bot, phases 1 and 2 (2.11.0).
            "quality/cycle4/telegram-bot.md",
            # Phase 3: the collection box, written before its code, then its record.
            "quality/cycle4/collection-box.md",
            # Phase 4: nothing lost quietly, the / menu, posts shaped from the
            # phone; written before its code. Its record is in telegram-bot.md.
            "quality/cycle4/bot-phase4.md",
            # Phase 5: a guided first run, plans and reminders from the phone;
            # written before its code. Its record is in telegram-bot.md.
            "quality/cycle4/bot-phase5.md",
            # Phase 6: what connects, what comes back, what you have, and a
            # reply that rewrites; written before its code. Its record is in
            # telegram-bot.md.
            "quality/cycle4/bot-phase6.md",
            # Cycle 4, track 6: the phone pairing design (item 27) and the
            # answer on LinkedIn's public-client OAuth flow (decision D2).
            "PHONE_PAIRING_DESIGN.md",
            "OFFICIAL_POSTING_ROUTE.md",
            "UI_CONVENTIONS.md",
            "ICON_SYSTEM.md",
            "UI_AGENT_WORKFLOW.md",
            "linkedin_studio_reimagined_design.md",
            "README.md",
        ],
    },
    # ---- Kept for the record --------------------------------------------
    #
    # These are not deleted, because they are the project's own history and
    # several maintainer documents cite them. But the review that produced the
    # help articles found them contradicted by the code: "356 vaulted
    # blueprints" where the table holds a handful, Chart.js curves in an
    # interface that has none, a Chrome-only extension setup Chrome ignores,
    # "zero cloud egress" beside four egress categories that are on by
    # default. Filing them under help would be the studio repeating claims it
    # knows to be false, so they sit here, under a title that says so, and
    # the reader shows a notice above each one.
    {
        "id": "retired",
        "title": "Retired manuals and history",
        "blurb": "The original module manuals, early guides and the day by day build record. Kept for the record; they describe behaviour the studio no longer has.",
        "paths": [
            "modules/01_STUDIO_AND_EDITOR.md",
            "modules/02_SCHEDULE_AND_QUEUE.md",
            "modules/03_INBOUND_CRM.md",
            "modules/04_VIRAL_SWIPE_FILE.md",
            "modules/05_ANALYTICS.md",
            "modules/06_AI_COMMAND.md",
            "ENTERPRISE_USAGE.md",
            "GETTING_STARTED.md",
            "AI_ENGINE.md",
            "EXTENSION_AND_SYNC.md",
            "DESIGN.md",
            "PRD_AGNO_AGENTOS_MEDIA_STUDIO.md",
            "prudent_handoff/README_AGENT_INSTRUCTIONS.md",
            "prudent_handoff/DAY_01_IMPLEMENTATION_SPEC.md",
            "prudent_handoff/DAY_01_FEEDBACK.md",
            "prudent_handoff/DAY_01_ENGINEERING_OBSERVATIONS_AND_RISKS.md",
            "prudent_handoff/DAY_02_IMPLEMENTATION_SPEC.md",
            "prudent_handoff/DAY_02_FEEDBACK.md",
            "prudent_handoff/DAY_03_IMPLEMENTATION_SPEC.md",
            "prudent_handoff/DAY_03_FEEDBACK.md",
            "prudent_handoff/DAY_04_IMPLEMENTATION_SPEC.md",
            "prudent_handoff/DAY_04_FEEDBACK.md",
            "prudent_handoff/PRODUCTIZATION_FEEDBACK.md",
            "builder_feedback/DAY_03_FEEDBACK.md",
        ],
    },
]

# Path to section id. Built once from the table above, which is also where a
# duplicate would be caught rather than quietly overwriting an earlier entry.
_SECTION_OF_PATH = {}
for _section in HELP_SECTIONS:
    for _path in _section["paths"]:
        if _path in _SECTION_OF_PATH:
            raise ValueError(f"{_path} is filed under two help sections")
        _SECTION_OF_PATH[_path] = _section["id"]

_SECTION_BY_ID = {section["id"]: section for section in HELP_SECTIONS}

# Sections whose documents the reader marks as out of date.
RETIRED_SECTIONS = {"retired"}

# Sections written for whoever maintains the studio rather than uses it.
MAINTAINER_SECTIONS = {"maintainers"}


def section_kind(section_id):
    """
    "help", "reference" or "retired".

    The landing view gives help the cards and the other two a quieter row, and
    the reader puts a notice above a retired document. Both decisions read this
    rather than matching on a title, so renaming a section cannot silently move
    a contradicted manual back up among the help.
    """
    if section_id in RETIRED_SECTIONS:
        return "retired"
    if section_id in MAINTAINER_SECTIONS:
        return "reference"
    return "help"


# Sections a creator using the studio is not shown. Asked "restore my data",
# search answered with the engineering bug register and nothing else, and the
# Docs home listed 41 maintainer and retired documents beside the help. They
# stay readable by id, so a help article that links to one still opens it,
# and the developer switch brings them back for whoever maintains the studio.
INTERNAL_SECTIONS = MAINTAINER_SECTIONS | RETIRED_SECTIONS


def internal_documents_shown():
    """Whether maintainer and retired documents are listed and searched: in dev mode only."""
    try:
        from .devtools import is_dev_mode
    except ImportError:
        from devtools import is_dev_mode
    try:
        return bool(is_dev_mode())
    except Exception:
        return False


def hidden_document_paths(shown=None):
    """The paths of the documents section_hidden leaves out; empty in dev mode."""
    if internal_documents_shown() if shown is None else shown:
        return []
    return [path for section in HELP_SECTIONS if section["id"] in INTERNAL_SECTIONS for path in section["paths"]]


def section_hidden(section_id, shown=None):
    """
    Whether a section is left out of search and the Docs home.

    `shown` is internal_documents_shown(), passed by a caller that checks many
    sections at once so the setting is read once.
    """
    if section_id not in INTERNAL_SECTIONS:
        return False
    return not (internal_documents_shown() if shown is None else shown)

# Where a file that nobody has filed goes.
#
# It is its own section rather than an existing one, and it is named for what
# it is. A document quietly appended to "Building on it" reads as a decision
# somebody made; one sitting under "Not yet filed" reads as the open question
# it actually is, and the test that fails is what gets it moved.
UNFILED = {
    "id": "unfiled",
    "title": "Not yet filed",
    "blurb": "Indexed and readable, but nobody has said yet which part of the help this belongs to.",
}


def section_for_path(rel_path):
    """The help section a document belongs to, or the unfiled one."""
    return _SECTION_OF_PATH.get(str(rel_path or "").replace("\\", "/"), UNFILED["id"])


def section_meta(section_id):
    """Title and blurb for a section id."""
    return _SECTION_BY_ID.get(section_id, UNFILED)


def help_sections(docs_dir=None):
    """
    The sections, each carrying the documents filed under it.

    Ordered as HELP_SECTIONS is written, because that order is the reading
    order: installing it comes before using it, and the project's own history
    comes last. Within a section the written order wins too, so Getting Started
    sits above First Run rather than being alphabetised away from it.
    """
    library = document_library(docs_dir)
    by_path = {entry["path"]: entry for entry in library}

    shown = internal_documents_shown()
    sections = []
    for section in HELP_SECTIONS:
        documents = [by_path[path] for path in section["paths"] if path in by_path]
        # A packaged copy carries the help and not the project's own record,
        # so its retired section is empty. Listing it would show a heading
        # with nothing under it. A help section is always listed, because an
        # empty one is a packaging defect the release gates must see.
        if not documents and section_kind(section["id"]) != "help":
            continue
        sections.append({
            "id": section["id"],
            "title": section["title"],
            "blurb": section["blurb"],
            "kind": section_kind(section["id"]),
            "hidden": section_hidden(section["id"], shown),
            "documents": documents,
            "count": len(documents),
            "words": sum(entry["words"] for entry in documents),
        })

    stray = [entry for entry in library if entry["path"] not in _SECTION_OF_PATH]
    if stray:
        sections.append({
            "id": UNFILED["id"],
            "title": UNFILED["title"],
            "blurb": UNFILED["blurb"],
            "kind": "help",
            "hidden": False,
            "documents": stray,
            "count": len(stray),
            "words": sum(entry["words"] for entry in stray),
        })
    return sections


def resolve_document_path(document_id, docs_dir=None):
    """
    The absolute path an id refers to, or None.

    A lookup rather than a join: the id selects a row from a table of files this
    module walked, so nothing a caller sends is ever used to build a path.
    """
    wanted = str(document_id or "").lower()
    if not wanted:
        return None
    target_dir = docs_dir or DOCS_DIR
    for entry in document_library(target_dir):
        if entry["id"] == wanted:
            return os.path.join(target_dir, *entry["path"].split("/"))
    return None
