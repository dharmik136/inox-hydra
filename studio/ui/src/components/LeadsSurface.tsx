import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import { ArrowLeft, Copy, Download, ExternalLink, Loader2, Plus } from "lucide-react";
import {
  DM_STYLES,
  LEADS_CSV_URL,
  LEAD_STATUSES,
  copyExtensionPath,
  fetchAudiencePerson,
  fetchBrowserBridge,
  fetchLeadDmScript,
  fetchLeadOfferDraft,
  fetchLeadReview,
  fetchLeadTimeline,
  type FoldedReactions,
  fetchLeadsPage,
  forgetLead,
  launchBridge,
  generateLeadDm,
  removeLeadsNotOnYourPosts,
  updateLeadNotes,
  updateLeadStatus,
  type AudiencePersonFacts,
  type BrowserBridge,
  type Lead,
  type LeadInteraction,
  type LeadReview,
  type LeadStageEvent,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import type { SearchFocus } from "@/lib/search";
import { useRefresh } from "@/lib/refresh";
import { AddProspectPanel } from "./AddProspectPanel";

/** The timeline's lead: whether it was scored at all, and its tier under the one rule. */
type DossierLead = Lead & { scored?: boolean; qualification_tier?: string };

const TIER_LABELS: Record<string, string> = {
  TIER_1_VIP: "VIP",
  QUALIFIED: "Qualified",
  NURTURE: "Nurture",
  DISQUALIFIED: "Disqualified",
};

/** How many rows the stream reads and draws before asking. Five thousand drawn at once was 30,000 nodes. */
const STREAM_PAGE = 200;

/** The pause in typing after which the search box asks the server, so a word is one request, not five. */
const SEARCH_PAUSE_MS = 250;

/**
 * The CRM (blueprint section 11).
 *
 * A split inbox and dossier rather than a grid of KPI cards. The stream is a
 * compact table; the dossier reads like a research sheet on one person.
 */
export function LeadsSurface({ focus = null }: { focus?: SearchFocus | null } = {}) {
  const [leads, setLeads] = useState<Lead[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [selected, setSelected] = useState<string | null>(focus?.id ?? null);
  // The post the creator came from, for the lead they were opened on: a stage
  // change made in that dossier records it. Another lead chosen here has none.
  const [fromPost, setFromPost] = useState<{ lead: string; post: string } | null>(
    focus?.post ? { lead: focus.id, post: focus.post } : null,
  );
  // Below the md breakpoint there is room for one pane. A fixed 340 pixel
  // stream beside the rail left the dossier 0 pixels wide on a phone, so
  // choosing a lead changed nothing visible. There the stream and the dossier
  // take turns; from md up both are always shown and this has no effect.
  const [pane, setPane] = useState<"stream" | "dossier">(focus ? "dossier" : "stream");
  // The stream had no way to narrow it, so five thousand leads were one list
  // drawn in full; then the whole list, 49,142 leads and 24 MB after three
  // years, was read on every visit to be filtered here. The server now does
  // the filtering and sends STREAM_PAGE rows at a time, the next page when
  // the creator asks for more.
  const [query, setQuery] = useState("");
  const [searched, setSearched] = useState("");
  const [stage, setStage] = useState("All");
  const [counts, setCounts] = useState({ matching: 0, total: 0 });
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  // Whether the add-a-prospect panel is open. A lead no longer has to come from
  // LinkedIn: it can be entered here, pasted from a booking, or imported as a list.
  const [adding, setAdding] = useState(false);
  // Answers that arrive after the filters changed again are dropped.
  const request = useRef(0);
  const loadedRows = useRef(STREAM_PAGE);

  useEffect(() => {
    const timer = window.setTimeout(() => setSearched(query), SEARCH_PAUSE_MS);
    return () => window.clearTimeout(timer);
  }, [query]);

  const load = useCallback(
    (rows: number) => {
      const ticket = ++request.current;
      fetchLeadsPage({ status: stage, query: searched, limit: Math.max(STREAM_PAGE, rows) })
        .then((page) => {
          if (ticket !== request.current) return;
          setLeads(page.leads);
          loadedRows.current = Math.max(STREAM_PAGE, page.leads.length);
          setCounts({ matching: page.matching, total: page.total });
          setNextCursor(page.next_cursor);
          // Open on the first lead so the dossier is never an empty panel next
          // to a populated list.
          setSelected((current) => current ?? page.leads[0]?.id ?? null);
          setFailed(false);
        })
        .catch(() => {
          if (ticket === request.current) setFailed(true);
        });
    },
    [stage, searched],
  );

  // The first page, whenever the stage or the search changes.
  useEffect(() => {
    load(STREAM_PAGE);
  }, [load]);

  // Re-read after an action so the row and the dossier cannot disagree about
  // a lead's status. The stream shows the status on every row, so a change
  // made in the dossier is visible in two places at once or in neither. As
  // many rows as are on screen are read again, so the list does not jump.
  const loadRef = useRef(load);
  loadRef.current = load;
  const reload = useCallback(() => loadRef.current(loadedRows.current), []);

  const showMore = () => {
    if (!nextCursor || loadingMore) return;
    const ticket = request.current;
    setLoadingMore(true);
    fetchLeadsPage({ status: stage, query: searched, cursor: nextCursor, limit: STREAM_PAGE })
      .then((page) => {
        if (ticket !== request.current) return;
        setLeads((current) => {
          const rows = [...(current ?? []), ...page.leads];
          loadedRows.current = rows.length;
          return rows;
        });
        setCounts({ matching: page.matching, total: page.total });
        setNextCursor(page.next_cursor);
      })
      .catch(() => {
        if (ticket === request.current) setFailed(true);
      })
      .finally(() => setLoadingMore(false));
  };

  // People the bridge captured from the other window appear on coming back
  // to this one, and the list returns by itself after an outage.
  useRefresh(reload);

  // A lead opened from search is selected at once: the dossier reads the
  // person by id, whichever page their row is on. The filters are cleared so
  // the stream is the whole list again. Keyed on the nonce so choosing the
  // same person twice still scrolls back to them.
  useEffect(() => {
    if (!focus) return;
    setSelected(focus.id);
    setFromPost(focus.post ? { lead: focus.id, post: focus.post } : null);
    setPane("dossier");
    setQuery("");
    setSearched("");
    setStage("All");
  }, [focus]);

  // Their row is brought into view once it is drawn.
  useEffect(() => {
    if (!focus || !leads?.some((lead) => lead.id === focus.id)) return;
    window.requestAnimationFrame(() => {
      document.querySelector(`[data-lead-id="${CSS.escape(focus.id)}"]`)?.scrollIntoView({ block: "nearest" });
    });
  }, [focus, leads]);

  if (failed && !leads) return <Centered>LEAD PIPELINE UNAVAILABLE</Centered>;
  if (!leads) return <Centered>LOADING LEADS</Centered>;
  if (counts.total === 0) {
    return (
      <>
        <EmptyStream onAdd={() => setAdding(true)} />
        {adding && <AddProspectPanel onClose={() => setAdding(false)} onChanged={reload} />}
      </>
    );
  }

  return (
    <div className="flex h-full min-h-0">
      <section
        aria-label="Lead stream"
        className={cn(
          "w-full shrink-0 flex-col border-edge md:flex md:w-[340px] md:border-r",
          pane === "stream" ? "flex" : "hidden",
        )}
      >
        <div className="flex items-baseline justify-between gap-2 px-4 pt-4 pb-2">
          <h1 className="studio-label">Lead stream</h1>
          <div className="flex items-baseline gap-2">
            <p className="studio-meta text-[10px]">
              {counts.matching === counts.total ? counts.total : `${counts.matching} OF ${counts.total}`}
            </p>
            <button
              type="button"
              onClick={() => setAdding(true)}
              className="studio-meta flex items-center gap-1 text-[10px] text-ink-muted transition-colors hover:text-ink-primary"
            >
              <Plus className="size-3" strokeWidth={2} aria-hidden="true" />
              Add
            </button>
            {/* A download, not a fetch: the route streams a file, so the
                browser is the right thing to hand it to. */}
            <a
              href={LEADS_CSV_URL}
              className="studio-meta flex items-center gap-1 text-[10px] text-ink-muted transition-colors hover:text-ink-primary"
            >
              <Download className="size-3" strokeWidth={2} aria-hidden="true" />
              CSV
            </a>
          </div>
        </div>
        <div className="flex gap-2 px-4 pb-2">
          <input
            type="search"
            aria-label="Find a lead"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            // The box holds 151 px at this width; the notes are searched too,
            // which the tooltip says (R3 search, R5 fit).
            placeholder="Name, company, headline"
            title="Searches each lead's name, company, headline and notes"
            className="min-w-0 flex-1 rounded-md border border-edge bg-ink px-2.5 py-1 text-[12px] text-ink-primary placeholder:text-ink-muted focus:border-edge-strong focus:outline-none"
          />
          <select
            aria-label="Stage"
            value={stage}
            onChange={(event) => setStage(event.target.value)}
            className="rounded-md border border-edge bg-ink px-1.5 py-1 text-[12px] text-ink-secondary focus:border-edge-strong focus:outline-none"
          >
            <option value="All">Every stage</option>
            {LEAD_STATUSES.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </select>
        </div>
        {notice && (
          <p role="status" className="studio-meta border-b border-edge px-4 py-2 text-[10px] leading-snug text-ink-secondary">
            {notice}
          </p>
        )}
        <LeadReviewPanel onChanged={reload} />
        <ul className="min-h-0 flex-1 overflow-y-auto">
          {leads.length === 0 && (
            <li className="studio-meta px-4 py-3 text-[10px] text-ink-muted">NO LEAD MATCHES</li>
          )}
          {leads.map((lead) => (
            <li key={lead.id}>
              <button
                type="button"
                data-lead-id={lead.id}
                onClick={() => {
                  setSelected(lead.id);
                  setPane("dossier");
                }}
                aria-current={selected === lead.id ? "true" : undefined}
                className={cn(
                  "relative w-full border-b border-edge px-4 py-3 text-left",
                  "transition-colors duration-(--studio-motion-fast) ease-(--ease-standard)",
                  selected === lead.id ? "bg-soft" : "hover:bg-soft/60",
                )}
              >
                {selected === lead.id && (
                  <motion.span
                    layoutId="lead-active"
                    className="absolute inset-y-0 left-0 w-0.5 bg-signal-orange"
                    transition={{ duration: 0.22, ease: [0.32, 0.72, 0.24, 1] }}
                  />
                )}
                <p className="truncate text-[13px] font-medium text-ink-primary">{lead.name}</p>
                {lead.headline && (
                  <p className="mt-0.5 truncate text-[11px] text-ink-muted">{lead.headline}</p>
                )}
                <p className="studio-meta mt-1.5 text-[10px]">
                  {(lead.engagement_type ?? "ENGAGED").toUpperCase()}
                  <span className="mx-1.5 text-ink-muted">·</span>
                  {lead.status.toUpperCase()}
                </p>
              </button>
            </li>
          ))}
          {nextCursor && (
            <li className="px-4 py-3">
              <button
                type="button"
                onClick={showMore}
                disabled={loadingMore}
                className="studio-meta text-[10px] text-ink-muted transition-colors hover:text-ink-primary disabled:opacity-60"
              >
                Show more
              </button>
              <span className="studio-meta ml-2 text-[10px] text-ink-muted">
                {loadingMore ? "LOADING" : `${Math.max(0, counts.matching - leads.length)} NOT SHOWN YET`}
              </span>
            </li>
          )}
        </ul>
      </section>

      <div className={cn("min-w-0 flex-1 overflow-y-auto md:block", pane === "dossier" ? "block" : "hidden")}>
        <button
          type="button"
          onClick={() => setPane("stream")}
          className="studio-meta flex items-center gap-1 px-4 pt-4 text-[10px] text-ink-muted transition-colors hover:text-ink-primary md:hidden"
        >
          <ArrowLeft className="size-3" strokeWidth={2} aria-hidden="true" />
          Back to the lead stream
        </button>
        {selected ? (
          <Dossier
            leadId={selected}
            fromPost={fromPost && fromPost.lead === selected ? fromPost.post : null}
            onChanged={reload}
            onForgotten={(name) => {
              setNotice(`FORGOT ${name.toUpperCase()}, WITH EVERYTHING THE STUDIO HAD RECORDED ABOUT THEM.`);
              setSelected(null);
              setPane("stream");
              reload();
            }}
          />
        ) : null}
      </div>

      {adding && <AddProspectPanel onClose={() => setAdding(false)} onChanged={reload} />}
    </div>
  );
}

/**
 * The person dossier. A research sheet, not a modal.
 */
/**
 * Reactions older than 24 months that Storage and privacy folded into
 * counts. They are still engagements, so the dossier counts them rather than
 * dropping them; which posts they were on is what the fold gave up.
 */
function FoldedReactionsNote({ folded }: { folded: FoldedReactions }) {
  return (
    <p className="studio-meta mt-3 border-l border-edge pl-3 text-[10px] text-ink-muted">
      {folded.count} {folded.count === 1 ? "REACTION" : "REACTIONS"} MORE THAN 24 MONTHS AGO
      {folded.on_your_posts ? `, ${folded.on_your_posts} ON YOUR POSTS` : ""}. KEPT AS A COUNT; WHICH POSTS IS NO
      LONGER RECORDED.
    </p>
  );
}

function Dossier({
  leadId,
  fromPost = null,
  onChanged,
  onForgotten,
}: {
  leadId: string;
  /** The post this dossier was opened from, which a stage change made here records. */
  fromPost?: string | null;
  onChanged: () => void;
  onForgotten: (name: string) => void;
}) {
  const [data, setData] = useState<{ lead: DossierLead; interactions: LeadInteraction[]; stage_history?: LeadStageEvent[]; folded_reactions?: FoldedReactions | null } | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  // The label travels with the text, so the panel can say which of the four
  // controls wrote what is in it. A draft whose provenance is invisible is one
  // the creator cannot judge.
  const [draft, setDraft] = useState<{ label: string; text: string } | null>(null);
  const [drafting, setDrafting] = useState<string | null>(null);
  const [topic, setTopic] = useState("");
  const [offer, setOffer] = useState("");
  const [copied, setCopied] = useState(false);
  // A draft has been copied to send on LinkedIn, so the next step, saying it
  // went, is offered beside it rather than two clicks away in the pipeline.
  const [handedOver, setHandedOver] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  // When the bridge first and last read an engagement of theirs, how often,
  // and whether the archive lists them as a connection. Read on its own, so
  // a failure here leaves the rest of the dossier standing.
  const [facts, setFacts] = useState<AudiencePersonFacts | null>(null);

  const refresh = useCallback(async () => {
    setData(await fetchLeadTimeline(leadId));
  }, [leadId]);

  useEffect(() => {
    let live = true;
    setFacts(null);
    fetchAudiencePerson(leadId)
      .then((answer) => live && setFacts(answer))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [leadId]);

  /**
   * One path for all four drafting controls.
   *
   * They differ only in which route they call, so sharing the in-flight key,
   * the error surface and the panel write keeps them from drifting into four
   * slightly different behaviours on failure.
   */
  const draftWith = useCallback(
    async (key: string, label: string, produce: () => Promise<string>) => {
      setDrafting(key);
      setActionError(null);
      setCopied(false);
      try {
        setDraft({ label, text: await produce() });
      } catch (caught) {
        setActionError(caught instanceof Error ? caught.message : "The draft was refused.");
      } finally {
        setDrafting(null);
      }
    },
    [],
  );

  useEffect(() => {
    let live = true;
    setData(null);
    setFailed(false);
    setDraft(null);
    setDrafting(null);
    setCopied(false);
    setHandedOver(false);
    // The topic is about the creator's own posting, not about the lead, so it
    // survives moving between people in the stream. Clearing it would make a
    // creator retype the same subject for every lead in a session.
    setActionError(null);
    fetchLeadTimeline(leadId)
      .then((result) => live && setData(result))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [leadId]);
  // A new comment from this person, or a dossier that failed in an outage,
  // is read again on coming back to the window and when the studio returns.
  useRefresh(() =>
    fetchLeadTimeline(leadId).then((result) => {
      setData((current) => (current === null || current.lead.id === leadId ? result : current));
      setFailed(false);
    }),
  );

  if (failed && !data) return <Centered>DOSSIER UNAVAILABLE</Centered>;
  if (!data) return <Centered>LOADING DOSSIER</Centered>;

  const { lead, interactions } = data;
  // The opening of the post this dossier was opened from, as this person's
  // engagement on it names it (one post can be spelled two ways by LinkedIn).
  const postOpening = (urn: string): string | null => {
    const id = urn.match(/(\d{6,})$/)?.[1];
    const on = interactions.find((item) => item.post_urn === urn || (id && item.post_urn?.endsWith(id)));
    return on?.post_excerpt ?? null;
  };
  const folded = data.folded_reactions ?? null;
  const ownEngagements = ownPostEngagements(interactions);
  // A suggested reply is stored per interaction, so the most recent one that
  // carries a draft is the one worth offering.
  const suggested = interactions.find((entry) => entry.suggested_dm_reply)?.suggested_dm_reply ?? null;
  // A DM is drafted from something the lead actually said, so without a
  // comment there is nothing to draft from and the control says so.
  const commented = interactions.find((entry) => entry.comment_text) ?? null;
  const latestComment = commented?.comment_text ?? null;
  // The post they commented on, when the studio holds it. The page shows it
  // ("ON YOUR POST: ..."), and the reply used to ask the creator to type it
  // again before it would draft anything.
  const commentedPost = postNamed(commented?.post_origin === "yours" ? commented.post_excerpt : null);
  // A comment on a post the studio does not hold: the reply asks for it
  // rather than naming another post. It once named the latest post they had
  // only reacted to, thanking them for a comment they never left there.
  const commentPostUnknown = commented !== null && commentedPost === null;
  // For the openers, which name a post they engaged with in any way: the
  // commented one, else the latest of yours they reacted to.
  const knownPost =
    commentedPost ??
    postNamed(interactions.find((entry) => entry.post_origin === "yours" && entry.post_excerpt)?.post_excerpt);
  const aboutPost = topic.trim() || knownPost || "";
  const replyPost = topic.trim() || commentedPost || "";

  // Left aligned against the stream rather than centred in the leftover space,
  // which on a wide window opens a gap between the two halves and makes the
  // split read as two unrelated panels.
  return (
    <article className="max-w-[124ch] px-4 py-6 md:px-8 md:py-8">
      <p className="studio-label">{lead.status}</p>
      {/* A section of the Leads page, whose heading is the stream's label. */}
      <h2 className="studio-title mt-2">{lead.name}</h2>
      {lead.headline && <p className="mt-2 text-[14px] text-ink-secondary">{lead.headline}</p>}
      {/* Stored on every captured lead and never shown, so a creator who
          wanted to look at the person before messaging them had to search
          LinkedIn by name, and could open the wrong one. */}
      {profileLink(lead) && (
        <a
          href={profileLink(lead) as string}
          target="_blank"
          rel="noreferrer"
          className="studio-meta mt-2 inline-flex items-center gap-1 text-[10px] text-ink-muted transition-colors hover:text-ink-primary"
        >
          <ExternalLink className="size-3" strokeWidth={2} aria-hidden="true" />
          OPEN THEIR PROFILE ON LINKEDIN
        </a>
      )}

      <div className="grid gap-x-10 xl:grid-cols-2">
      <div>
      <dl className="mt-6 grid grid-cols-1 gap-x-6 gap-y-2 border-y border-edge py-4 sm:grid-cols-2">
        <Field label="Company" value={lead.company} />
        <Field label="Seniority" value={lead.seniority_level} />
        {/* A captured lead is scored at capture, and a student's 0 is a low
            fit, not a missing score. Only a lead added by hand has none; the
            server says which, with the tier under the one rule. Reading every
            0 as unscored made a low fit look like a capture problem. */}
        <Field
          label="ICP score"
          value={
            lead.scored === false
              ? "Not scored"
              : `${lead.icp_score.toFixed(0)}${lead.qualification_tier ? ` · ${TIER_LABELS[lead.qualification_tier] ?? lead.qualification_tier}` : ""}`
          }
        />
        {/* First seen used to be when the lead's row was made. These are the
            bridge's own readings of their engagements, from lead_interactions:
            the first, the last, and how many readings in all. */}
        {facts && facts.engagements > 0 ? (
          <>
            <Field label="First seen" value={facts.first_seen_at ? localDate(facts.first_seen_at) : null} />
            <Field label="Last seen" value={facts.last_seen_at ? localDate(facts.last_seen_at) : null} />
            <Field label="Times seen" value={facts.times_seen} />
          </>
        ) : (
          <Field label="Added" value={lead.created_at ? localDate(lead.created_at) : null} />
        )}
      </dl>
      {facts && facts.engagements > 0 && (
        <p className="studio-meta mt-1.5 text-[10px] text-ink-muted">
          SEEN MEANS READ BY THE BRIDGE, NOT WHEN THEY ACTED. TIMES SEEN COUNTS EVERY READING, THE SAME COMMENT READ AGAIN
          INCLUDED.
        </p>
      )}
      {facts && facts.connections_held > 0 && (
        <p className="mt-2 text-[12px] leading-snug text-ink-secondary">
          {facts.connection
            ? `Connected since ${facts.connection.connected_on ?? "a date the archive does not give"}, as of the archive of ${localDate(facts.connection.as_of)}.`
            : facts.member_id_only
              ? "Whether they are a connection cannot be told: the bridge read their profile link as a member number, which the archive's connections cannot be matched to."
              : `Not among your connections, as of the archive of ${facts.connections_as_of ? localDate(facts.connections_as_of) : "your import"}.`}
        </p>
      )}

      {/* Where this person actually met the creator's writing, as opposed to
          "Recent interactions" below, which is every interaction in order
          regardless of whose post it was on. Omitted rather than shown empty
          when nothing they did was on one of your posts: that is the ordinary
          case for a lead captured from someone else's comment section. */}
      {ownEngagements.length > 0 && (
        <section className="mt-6">
          <p className="studio-label mb-2">Engagement with your posts</p>
          <ul className="flex flex-col gap-2">
            {ownEngagements.map((row) => (
              <li key={row.key} className="border-l border-edge pl-3">
                <p className="text-[13px] leading-snug text-ink-secondary">{postNamed(row.excerpt) ?? "A post the studio does not hold the text of"}</p>
                <p className="studio-meta mt-0.5 text-[10px] text-ink-muted">
                  {row.commented > 0 && `${row.commented} comment${row.commented === 1 ? "" : "s"}`}
                  {row.commented > 0 && row.other > 0 && ", "}
                  {row.other > 0 && `${row.other} reaction${row.other === 1 ? "" : "s"}`}
                  <span className="mx-1.5">·</span>
                  LAST {localDate(row.lastAt).toUpperCase()}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="mt-6">
        <p className="studio-label mb-2">Recent interactions</p>
        {interactions.length === 0 ? (
          /* The interactions table can be empty for a lead that still records
             an engagement, because the engagement that captured the lead is
             stored on the lead row and never written as a timeline entry. The
             stream card reads that field, so a dossier that only reads the
             table said NO INTERACTIONS RECORDED next to a card that said
             COMMENTED, about the same person on the same screen.

             What is shown here is that same field and nothing more. The date
             is labelled as when the studio recorded the lead, which is what
             created_at means, rather than presented as the moment they
             engaged, which is not stored. */
          folded ? (
            <FoldedReactionsNote folded={folded} />
          ) : lead.engagement_type ? (
            <div className="border-l border-edge pl-3">
              <p className="studio-meta text-[10px]">
                {lead.engagement_type.toUpperCase()}
                <span className="mx-1.5 text-ink-muted">·</span>
                CAPTURED {lead.created_at ? localDate(lead.created_at).toUpperCase() : ""}
              </p>
              <p className="studio-meta mt-1 text-[10px] text-ink-muted">
                THE ENGAGEMENT THAT CAPTURED THIS LEAD. NO TIMELINE ENTRIES BEYOND IT.
              </p>
            </div>
          ) : (
            <p className="studio-meta text-ink-muted">NO INTERACTIONS RECORDED</p>
          )
        ) : (
          <>
          <ul className="flex flex-col gap-3">
            {interactions.slice(0, 8).map((entry) => (
              <li key={entry.id} className="border-l border-edge pl-3">
                <p className="studio-meta text-[10px]">
                  {(entry.interaction_type ?? "INTERACTION").toUpperCase()}
                  <span className="mx-1.5 text-ink-muted">·</span>
                  {entry.interacted_at ? localDateTime(entry.interacted_at).toUpperCase() : ""}
                </p>
                {entry.comment_text && (
                  <p className="mt-1 text-[13px] leading-snug text-ink-secondary">{entry.comment_text}</p>
                )}
                {/* Which post it was on. The URN was stored and never shown,
                    and the reply controls asked the creator to type the post
                    from memory. */}
                {entry.post_origin === "yours" && (
                  <p className="studio-meta mt-1 text-[10px] text-ink-muted">
                    ON YOUR POST{entry.post_excerpt ? `: ${entry.post_excerpt}` : ""}
                  </p>
                )}
                {entry.post_origin === "not_yours" && (
                  <p className="studio-meta mt-1 text-[10px] text-signal-orange-text">
                    ON SOMEONE ELSE&rsquo;S POST, CAPTURED BEFORE THE STUDIO KNEW WHICH POSTS WERE YOURS
                  </p>
                )}
              </li>
            ))}
          </ul>
          {folded && <FoldedReactionsNote folded={folded} />}
          </>
        )}
      </section>

      </div>

      <div>
      <LeadNotes
        leadId={lead.id}
        notes={lead.notes}
        onSaved={async () => {
          await refresh();
          onChanged();
        }}
      />

      <section className="mt-6">
        <p className="studio-label mb-2">Pipeline</p>
        {/* The four the backend accepts. Anything else is a 400, so the
            control offers exactly those rather than free text. Writing through
            the endpoint also keeps `status` and `lead_status` in step: they are
            two vocabularies over one lead, and a direct write to either leaves
            the funnel reading the other. */}
        <div className="flex flex-wrap gap-1">
          {LEAD_STATUSES.map((candidate) => (
            <button
              key={candidate}
              type="button"
              disabled={busy}
              onClick={async () => {
                if (candidate === lead.status) return;
                setBusy(true);
                setActionError(null);
                try {
                  await updateLeadStatus(lead.id, candidate, fromPost);
                  await refresh();
                  onChanged();
                } catch (caught) {
                  setActionError(caught instanceof Error ? caught.message : "The change was refused.");
                } finally {
                  setBusy(false);
                }
              }}
              aria-pressed={candidate === lead.status}
              className={cn(
                "rounded-full border px-2.5 py-0.5 text-[11px]",
                "transition-colors duration-(--studio-motion-fast) ease-(--ease-standard)",
                candidate === lead.status
                  ? "border-edge-strong bg-soft text-ink-primary"
                  : "border-edge text-ink-muted hover:text-ink-secondary",
                busy && "opacity-50",
              )}
            >
              {candidate}
            </button>
          ))}
        </div>
        {/* Opened from a post (Replies, or a post's detail): a change made
            here records that post, so "which post brought the people I ended
            up talking to" has an answer. */}
        {fromPost && (
          <p className="studio-meta mt-2 text-[10px] text-ink-muted">
            OPENED FROM YOUR POST
            {postOpening(fromPost) ? ` "${postOpening(fromPost)}"` : ""}: A STAGE CHANGE HERE RECORDS IT
          </p>
        )}
        {/* How this lead got here, and from which post where one was in view. */}
        {(data.stage_history ?? []).length > 0 && (
          <ol className="mt-2 flex flex-col gap-0.5">
            {(data.stage_history ?? []).map((event) => (
              <li key={event.changed_at} className="studio-meta text-[10px] text-ink-muted">
                {localDate(event.changed_at).toUpperCase()}: {event.from_status ?? "NEW"} TO {event.to_status.toUpperCase()}
                {event.post_urn
                  ? event.post_excerpt
                    ? `, FROM YOUR POST "${event.post_excerpt}"`
                    : ", FROM ONE OF YOUR POSTS"
                  : ""}
              </li>
            ))}
          </ol>
        )}
      </section>

      {/* Drafting a message.
       *
       * This used to offer one control, a reply built from something the lead
       * said, which left every lead who reacted rather than commented with a
       * disabled button and the sentence NO COMMENT TO DRAFT A REPLY FROM. That
       * read as a limit of the product and was not one: the backend also writes
       * three openers from the stored row alone, which is present for every
       * lead in the stream, and nothing called it.
       *
       * So the four sit together, and which ones are available depends on what
       * is actually known about the person rather than on which route existed
       * first. The reply is listed last because it needs a comment; the two
       * openers never do, and the offer needs only what you would share. */}
      <section className="mt-6">
        <p className="studio-label mb-1">Draft a message</p>
        <p className="mb-3 text-[12px] leading-snug text-ink-muted">
          Written only from this lead&rsquo;s record and what you type below, then yours to edit.
          Nothing is sent from here; LinkedIn DMs are not something this studio can do on your behalf.
        </p>

        {/* The template writes "my recent post on ...". When the studio
            holds the post they engaged with, the draft names that post unless
            the creator types a subject here; when it does not, it never
            guesses one, because a draft that names the wrong topic is worse
            than one that says "my recent post". */}
        <label className="mb-3 block">
          <span className="studio-meta text-[10px] text-ink-muted">THE POST THEY ENGAGED WITH</span>
          <input
            type="text"
            value={topic}
            onChange={(event) => setTopic(event.target.value)}
            placeholder={
              commentPostUnknown
                ? "Needed for Reply to their comment: the studio does not hold the post they commented on"
                : knownPost
                ? `Optional. Left blank, the draft names the post they engaged with: ${knownPost}`
                : "Optional. Left blank, the draft says only “my recent post”"
            }
            className="mt-1 w-full rounded-md border border-edge bg-ink px-2.5 py-1.5 text-[13px] text-ink-primary placeholder:text-ink-muted focus:border-edge-strong focus:outline-none"
          />
        </label>

        {/* An offer is only true when you say what it is. The control used to
            offer the original author's "architecture blueprint" and a diagram
            under every creator's name. */}
        <label className="mb-3 block">
          <span className="studio-meta text-[10px] text-ink-muted">WHAT YOU WOULD SHARE WITH THEM</span>
          <input
            type="text"
            value={offer}
            onChange={(event) => setOffer(event.target.value)}
            placeholder="Needed for Offer something, for example “the checklist I use for orders”"
            className="mt-1 w-full rounded-md border border-edge bg-ink px-2.5 py-1.5 text-[13px] text-ink-primary placeholder:text-ink-muted focus:border-edge-strong focus:outline-none"
          />
        </label>

        <div className="flex flex-wrap gap-1">
          {DM_STYLES.map((style) => (
            <DraftButton
              key={style.id}
              label={style.label}
              pending={drafting === style.id}
              disabled={drafting !== null}
              onPress={() =>
                void draftWith(style.id, style.label, () => fetchLeadDmScript(lead.id, style.id, aboutPost))
              }
            />
          ))}
          <DraftButton
            label="Offer something"
            pending={drafting === "offer"}
            disabled={drafting !== null || !offer.trim()}
            hint={offer.trim() ? undefined : "Say what you would share with them, above"}
            onPress={() =>
              void draftWith("offer", "Offer something", () => fetchLeadOfferDraft(lead.id, offer, aboutPost))
            }
          />
          <DraftButton
            label="Reply to their comment"
            pending={drafting === "reply"}
            disabled={drafting !== null || !latestComment}
            hint={latestComment ? undefined : "This lead has left no comment to reply to"}
            onPress={() =>
              void draftWith("reply", "Reply to their comment", () =>
                generateLeadDm(lead.name, latestComment as string, replyPost || undefined),
              )
            }
          />
        </div>

        {draft ?? suggested ? (
          <div className="mt-3">
            <div className="mb-1.5 flex items-baseline justify-between gap-3">
              <p className="studio-meta text-[10px] text-ink-muted">
                {draft ? draft.label.toUpperCase() : "SAVED WITH AN EARLIER INTERACTION"}
              </p>
              <button
                type="button"
                onClick={() => {
                  // COPIED once the browser has taken the text, and not before.
                  // The draft is above the message line, and a later copy that
                  // works takes the refusal away; other messages stay.
                  const refusal = "The browser refused the copy. Select the text above and copy it.";
                  const refused = () => setActionError(refusal);
                  if (!navigator.clipboard?.writeText) {
                    refused();
                    return;
                  }
                  navigator.clipboard
                    .writeText(draft?.text ?? suggested ?? "")
                    .then(() => {
                      setActionError((current) => (current === refusal ? null : current));
                      setCopied(true);
                      setHandedOver(true);
                      window.setTimeout(() => setCopied(false), 1600);
                    })
                    .catch(refused);
                }}
                className="studio-meta flex items-center gap-1 text-[10px] text-ink-muted transition-colors hover:text-ink-primary"
              >
                <Copy className="size-3" strokeWidth={2} aria-hidden="true" />
                {copied ? "COPIED" : "COPY"}
              </button>
            </div>
            <p className="rounded-md border border-edge bg-ink p-3 text-[13px] leading-relaxed whitespace-pre-wrap text-ink-secondary">
              {draft?.text ?? suggested}
            </p>
            {handedOver && lead.status === "New Lead" && (
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <p className="text-[12px] text-ink-muted">Sent it on LinkedIn?</p>
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    setActionError(null);
                    try {
                      await updateLeadStatus(lead.id, "Outreach Sent", fromPost);
                      await refresh();
                      onChanged();
                    } catch (caught) {
                      setActionError(caught instanceof Error ? caught.message : "The change was refused.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                  className="rounded-full border border-edge-strong px-2.5 py-0.5 text-[11px] text-ink-primary transition-colors hover:bg-soft disabled:opacity-50"
                >
                  Mark as Outreach Sent
                </button>
              </div>
            )}
          </div>
        ) : (
          /* Nothing is generated on render. Drafting is an action the creator
             takes, because these are words that go out under their name. */
          <p className="studio-meta mt-3 text-ink-muted">NOTHING DRAFTED FOR THIS LEAD YET</p>
        )}

        {actionError && (
          <p role="status" className="studio-meta mt-2 text-signal-orange-text">
            {actionError}
          </p>
        )}
      </section>
      </div>
      </div>

      <ForgetLead lead={lead} onForgotten={() => onForgotten(lead.name)} />
    </article>
  );
}

/**
 * What deleting a person does not reach. Backups rotate, and a person deleted
 * here stays in the older ones until they go; Storage and privacy can remove
 * them from backups too (batch R4's secure delete).
 */
const BACKUPS_KEEP_THEM = "Older backups still hold them until rotation removes those backups; to remove them from backups too, use Settings, Storage and privacy.";

/**
 * A post, named the way a drafted message can quote it: its first sentence,
 * at most 80 characters of whole words, in quotation marks, without the
 * closing stop the template adds itself. Null when there is no text.
 */
function postNamed(excerpt: string | null | undefined): string | null {
  const text = (excerpt ?? "").trim();
  if (!text) return null;
  const sentence = (text.match(/^.+?[.!?](?=\s|$)/)?.[0] ?? text).replace(/[.!?:]+$/, "");
  let named = "";
  for (const word of sentence.split(/\s+/)) {
    if (`${named} ${word}`.trim().length > 80) break;
    named = `${named} ${word}`.trim();
  }
  named = named || sentence.slice(0, 80);
  return named ? `“${named}”` : null;
}

/** One of the creator's own posts this person actually engaged with. */
interface OwnPostEngagement {
  key: string;
  excerpt: string | null;
  commented: number;
  other: number;
  lastAt: string;
}

/**
 * This person's engagement history on the creator's own posts, one row per
 * post, newest first: how many times they commented, how many times they
 * reacted, and when they last did either.
 *
 * Grouped from the full interaction list, not the handful shown as "Recent
 * interactions": a person who reacted to the same post three years running
 * is one row here and three there. post_origin is only ever "yours" once a
 * post's own identity resolves to a row in own_posts, which a split post
 * identity used to leave wrong for over a third of posts.
 */
function ownPostEngagements(interactions: LeadInteraction[]): OwnPostEngagement[] {
  const byPost = new Map<string, OwnPostEngagement>();
  for (const entry of interactions) {
    if (entry.post_origin !== "yours") continue;
    const key = entry.post_urn || entry.post_id || "unknown";
    const row = byPost.get(key) ?? { key, excerpt: entry.post_excerpt ?? null, commented: 0, other: 0, lastAt: entry.interacted_at };
    if ((entry.interaction_type ?? "").toUpperCase() === "COMMENT") row.commented += 1;
    else row.other += 1;
    if (!row.excerpt && entry.post_excerpt) row.excerpt = entry.post_excerpt;
    if (entry.interacted_at > row.lastAt) row.lastAt = entry.interacted_at;
    byPost.set(key, row);
  }
  return Array.from(byPost.values()).sort((a, b) => (a.lastAt < b.lastAt ? 1 : -1));
}

/**
 * The creator's own notes on a lead.
 *
 * They were shown and could not be changed here, so a note was only ever what
 * a capture or an import had written. Saving writes the notes and nothing
 * else; the stage is the pipeline control's.
 */
function LeadNotes({ leadId, notes, onSaved }: { leadId: string; notes: string | null; onSaved: () => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setText(notes ?? "");
    setEditing(false);
    setError(null);
  }, [leadId, notes]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await updateLeadNotes(leadId, text);
      await onSaved();
      setEditing(false);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The notes were not saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-6">
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <p className="studio-label">Notes</p>
        {!editing && (
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="studio-meta text-[10px] text-ink-muted transition-colors hover:text-ink-primary"
          >
            Edit notes
          </button>
        )}
      </div>
      {editing ? (
        <>
          <textarea
            aria-label="Notes about this lead"
            value={text}
            maxLength={2000}
            rows={4}
            onChange={(event) => setText(event.target.value)}
            className="w-full rounded-md border border-edge bg-ink px-2.5 py-1.5 text-[13px] leading-relaxed text-ink-primary focus:border-edge-strong focus:outline-none"
          />
          <div className="mt-2 flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void save()}
              className="flex items-center gap-1.5 rounded-md border border-edge px-2.5 py-1 text-[11px] text-ink-secondary transition-colors hover:bg-soft disabled:opacity-40"
            >
              {busy && <Loader2 className="size-3 animate-spin" aria-hidden="true" />}
              Save notes
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setText(notes ?? "");
                setEditing(false);
              }}
              className="studio-meta text-[10px] text-ink-muted hover:text-ink-primary"
            >
              CANCEL
            </button>
          </div>
        </>
      ) : notes ? (
        <p className="text-[13px] leading-relaxed whitespace-pre-wrap text-ink-secondary">{notes}</p>
      ) : (
        <p className="studio-meta text-ink-muted">NO NOTES YET</p>
      )}
      {error && (
        <p role="status" className="studio-meta mt-2 text-signal-orange-text">
          {error}
        </p>
      )}
    </section>
  );
}

/**
 * Forgetting a person, from their own dossier.
 *
 * The only removal on this screen was the bulk review of other people's
 * posts, so a creator asked to delete someone's data, or who captured the
 * wrong person, had to call the API. One press arms it and names the person;
 * the second removes them, with everything recorded about them, on the server
 * in one step.
 */
function ForgetLead({ lead, onForgotten }: { lead: Lead; onForgotten: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setConfirming(false);
    setError(null);
  }, [lead.id]);

  async function forget() {
    setBusy(true);
    setError(null);
    try {
      await forgetLead(lead.id);
      onForgotten();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The person was not forgotten.");
      setBusy(false);
    }
  }

  return (
    <section className="mt-8 border-t border-edge pt-4">
      <p className="mb-2 text-[12px] leading-snug text-ink-muted">
        Forgetting removes this person, everything they said, their stage history and your notes
        from this studio. Exports you made earlier still hold them. {BACKUPS_KEEP_THEM}
      </p>
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => (confirming ? void forget() : setConfirming(true))}
          className={cn(
            "rounded-md border px-2.5 py-1 text-[11px] transition-colors disabled:opacity-40",
            confirming
              ? "border-signal-orange bg-signal-orange text-on-signal"
              : "border-edge text-ink-secondary hover:bg-soft",
          )}
        >
          {confirming ? `Forget ${lead.name}, it cannot be undone` : "Forget this person"}
        </button>
        {confirming && (
          <button
            type="button"
            disabled={busy}
            onClick={() => setConfirming(false)}
            className="studio-meta text-[10px] text-ink-muted hover:text-ink-primary"
          >
            CANCEL
          </button>
        )}
      </div>
      {error && (
        <p role="status" className="studio-meta mt-2 text-signal-orange-text">
          {error}
        </p>
      )}
    </section>
  );
}

/**
 * One of the four drafting controls.
 *
 * Disabled carries a reason whenever there is one: a control that is greyed out
 * and silent about why reads as broken rather than as unavailable.
 */
function DraftButton({
  label,
  pending,
  disabled,
  hint,
  onPress,
}: {
  label: string;
  pending: boolean;
  disabled: boolean;
  hint?: string;
  onPress: () => void;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      title={hint}
      onClick={onPress}
      className={cn(
        "flex items-center gap-1 rounded-full border border-edge px-2.5 py-0.5 text-[11px] text-ink-secondary",
        "transition-colors duration-(--studio-motion-fast) ease-(--ease-standard)",
        "hover:border-edge-strong hover:text-ink-primary",
        disabled && "opacity-40 hover:border-edge hover:text-ink-secondary",
      )}
    >
      {pending && <Loader2 className="size-3 animate-spin" aria-hidden="true" />}
      {label}
    </button>
  );
}

/**
 * A stored time, read as the moment it was.
 *
 * SQLite writes UTC with no zone ("2026-10-19 04:43:00"). Sliced and printed
 * as it was, a comment made at 10:13 in India read 04:43, and a stage change
 * after 18:30 was dated the next day, while Today showed the same event in
 * local time. A stamp without a zone is UTC; the reader sees their own clock.
 */
function storedTime(stamp: string): Date {
  if (/^\d{4}-\d{2}-\d{2}$/.test(stamp)) return new Date(`${stamp}T00:00:00`);
  const iso = stamp.includes("T") ? stamp : stamp.replace(" ", "T");
  return new Date(/(Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`);
}

function localDate(stamp: string): string {
  const when = storedTime(stamp);
  return Number.isNaN(when.getTime())
    ? stamp.slice(0, 10)
    : when.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function localDateTime(stamp: string): string {
  const when = storedTime(stamp);
  return Number.isNaN(when.getTime())
    ? stamp.slice(0, 16)
    : when.toLocaleString(undefined, {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
}

/** A link to the person's LinkedIn profile, from whichever column holds it. */
function profileLink(lead: Lead): string | null {
  for (const candidate of [lead.profile_url, lead.linkedin_urn]) {
    if (candidate && /^https?:\/\/([a-z]+\.)?linkedin\.com\/in\//i.test(candidate)) return candidate;
  }
  return null;
}

/**
 * Leads captured before the studio could tell your posts from anyone else's.
 *
 * Until onboarding, the capture kept anyone engaging with any post on the
 * feed. Those people are not your audience and a message to them would thank
 * them for engaging with a post that was not yours. They are listed here only
 * once your post history has been imported to the end, because before that a
 * post the studio does not recognise may just be an older post of yours.
 *
 * Removal is a list you read and then confirm, never automatic, and the
 * studio re-checks each name at the moment of removal.
 */
function LeadReviewPanel({ onChanged }: { onChanged: () => void }) {
  const [review, setReview] = useState<LeadReview | null>(null);
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchLeadReview().then(setReview).catch(() => setReview(null));
  }, []);
  useEffect(load, [load]);

  if (!review) return null;
  const count = review.counts.not_yours;

  if (!review.history_complete) {
    if (review.counts.unknown === 0) return null;
    return (
      <p className="studio-meta border-b border-edge px-4 py-2 text-[10px] leading-snug text-ink-muted">
        IMPORT YOUR POSTS IN SETUP AND THE STUDIO CAN TELL WHICH OF THESE LEADS CAME FROM YOUR POSTS.
      </p>
    );
  }
  if (count === 0 && !note) return null;

  return (
    <div className="border-b border-edge px-4 py-2.5">
      {note && <p className="studio-meta text-[10px] text-ink-secondary">{note}</p>}
      {count > 0 && (
        <>
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            className="studio-meta text-left text-[10px] leading-snug text-signal-orange-text"
          >
            {count} {count === 1 ? "LEAD" : "LEADS"} ENGAGED ONLY WITH OTHER PEOPLE&rsquo;S POSTS. {open ? "HIDE" : "REVIEW"}
          </button>
          {open && (
            <div className="mt-2">
              <ul className="max-h-48 overflow-y-auto">
                {review.not_yours.map((lead) => (
                  <li key={lead.id} className="truncate text-[12px] text-ink-secondary">
                    {lead.name}
                    {lead.headline && <span className="text-ink-muted">, {lead.headline}</span>}
                  </li>
                ))}
              </ul>
              <div className="mt-2 flex items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    if (!confirming) {
                      setConfirming(true);
                      return;
                    }
                    setBusy(true);
                    try {
                      const result = await removeLeadsNotOnYourPosts(review.not_yours.map((l) => l.id));
                      setNote(
                        `REMOVED ${result.removed}.${result.kept ? ` KEPT ${result.kept} THAT HAVE SINCE ENGAGED WITH YOUR POSTS.` : ""}`,
                      );
                      setConfirming(false);
                      setOpen(false);
                      load();
                      onChanged();
                    } catch (caught) {
                      setNote(caught instanceof Error ? caught.message : "The removal was refused.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                  className={cn(
                    "rounded-md border px-2.5 py-1 text-[11px] transition-colors disabled:opacity-40",
                    confirming
                      ? "border-signal-orange bg-signal-orange text-on-signal"
                      : "border-edge text-ink-secondary hover:bg-soft",
                  )}
                >
                  {confirming ? `Delete these ${count}, it cannot be undone` : `Remove these ${count}`}
                </button>
                {confirming && (
                  <button
                    type="button"
                    onClick={() => setConfirming(false)}
                    className="studio-meta text-[10px] text-ink-muted hover:text-ink-primary"
                  >
                    CANCEL
                  </button>
                )}
              </div>
              {confirming && (
                <p className="mt-2 text-[12px] leading-snug text-ink-muted">{BACKUPS_KEEP_THEM}</p>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Field({ label, value }: { label: string; value: string | number | null }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-[11px] text-ink-muted">{label}</dt>
      <dd className="studio-meta truncate text-right text-ink-secondary">{value ?? "Unknown"}</dd>
    </div>
  );
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid h-full place-items-center px-8">
      <p className="studio-meta max-w-[40ch] text-center leading-relaxed text-ink-muted">{children}</p>
    </div>
  );
}

/**
 * The empty stream, and the reason it is empty.
 *
 * Leads arrive from an extension watching LinkedIn pages you open yourself.
 * Until it is loaded there is nothing to capture, so this surface stays empty
 * no matter how long it is left, and the previous copy stated that outcome
 * without offering the step that changes it.
 *
 * Which browsers can carry it is a measured fact, not a preference. Chrome
 * accepts --load-extension and ignores it, so listing it as an equal option
 * would send someone to the one browser where this silently does nothing.
 */
function EmptyStream({ onAdd }: { onAdd?: () => void }) {
  const [bridge, setBridge] = useState<BrowserBridge | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    fetchBrowserBridge()
      .then((result) => live && setBridge(result))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, []);

  async function open(browserId: string) {
    setBusy(browserId);
    setNote(null);
    try {
      const result = await launchBridge(browserId);
      setNote(result.message);
    } catch (caught) {
      setNote(caught instanceof Error ? caught.message : "The browser could not be launched.");
    } finally {
      setBusy(null);
    }
  }

  async function copyPath() {
    setBusy("copy");
    setNote(null);
    try {
      const copied = await copyExtensionPath();
      if (copied.ok) {
        setNote(`Copied to the clipboard: ${copied.path}`);
      } else {
        // The server's reason, with the path selected so Ctrl+C finishes the
        // job. Announcing a copy here sent people to paste whatever was
        // already on the clipboard into Load unpacked.
        setNote(copied.message || "The path could not be copied. Copy it from above by hand.");
        const shown = document.getElementById("extension-folder-path");
        if (shown) window.getSelection()?.selectAllChildren(shown);
      }
    } catch {
      setNote("The path could not be copied.");
    } finally {
      setBusy(null);
    }
  }

  const carriers = (bridge?.browsers ?? []).filter((b) => b.carries_extension === true);
  const others = (bridge?.browsers ?? []).filter((b) => b.carries_extension !== true);

  return (
    <div className="grid h-full place-items-center px-8">
      <div className="max-w-[54ch]">
        <h1 className="studio-label">No leads captured yet</h1>
        <p className="mt-3 text-[14px] leading-relaxed text-ink-secondary">
          Leads are captured passively, by an extension watching the LinkedIn pages you open
          yourself, and only from people engaging with your own posts. The studio needs to know
          which posts are yours, so this stays empty until the bridge is running and you have
          confirmed your profile in Setup.
        </p>
        {onAdd && (
          <button
            type="button"
            onClick={onAdd}
            className="mt-4 flex items-center gap-1.5 rounded-md bg-signal-orange px-3 py-1 text-[12px] font-medium text-on-signal transition-[filter] hover:brightness-110"
          >
            <Plus className="size-3.5" strokeWidth={1.75} aria-hidden="true" />
            Add a prospect by hand
          </button>
        )}

        {failed ? (
          <p className="studio-meta mt-5 text-ink-muted">BROWSER DETECTION UNAVAILABLE</p>
        ) : bridge === null ? (
          <p className="studio-meta mt-5 text-ink-muted">LOOKING FOR A BROWSER</p>
        ) : bridge.browsers.length === 0 ? (
          <p className="studio-meta mt-5 leading-relaxed text-ink-muted">
            NO CHROMIUM BROWSER FOUND ON THIS MACHINE. INSTALL EDGE OR BRAVE TO RUN THE BRIDGE.
          </p>
        ) : (
          <>
            {carriers.length > 0 && (
              <div className="mt-5">
                <p className="studio-meta mb-2 text-[10px]">OPEN LINKEDIN WITH THE BRIDGE</p>
                <div className="flex flex-wrap gap-2">
                  {carriers.map((browser) => (
                    <button
                      key={browser.id}
                      type="button"
                      onClick={() => void open(browser.id)}
                      disabled={busy !== null}
                      className="flex items-center gap-1.5 rounded-md bg-signal-orange px-3 py-1 text-[12px] font-medium text-on-signal transition-[filter] hover:brightness-110 disabled:opacity-40"
                    >
                      {busy === browser.id ? (
                        <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                      ) : (
                        <ExternalLink className="size-3.5" strokeWidth={1.75} aria-hidden="true" />
                      )}
                      {browser.name}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {others.length > 0 && (
              <p className="studio-meta mt-4 leading-relaxed text-ink-muted">
                {others.map((b) => b.name.toUpperCase()).join(", ")}{" "}
                {others.length === 1 ? "IS" : "ARE"} INSTALLED BUT{" "}
                {others.some((b) => b.carries_extension === false)
                  ? "IGNORES THE EXTENSION FLAG, SO THE BRIDGE WOULD NOT ATTACH."
                  : "HAS NOT BEEN CHECKED ON THIS MACHINE."}
              </p>
            )}

            <div className="mt-5 border-t border-edge pt-4">
              <p className="studio-meta mb-2 text-[10px]">OR LOAD IT BY HAND</p>
              <p className="text-[13px] leading-relaxed text-ink-secondary">
                Open your browser&rsquo;s extensions page, turn on developer mode, choose Load
                unpacked, and point it at this folder.
              </p>
              <button
                type="button"
                onClick={() => void copyPath()}
                disabled={busy !== null}
                className="mt-2 flex items-center gap-1.5 rounded-md border border-edge px-2.5 py-1 text-[12px] text-ink-secondary transition-colors hover:bg-soft hover:text-ink-primary disabled:opacity-40"
              >
                <Copy className="size-3.5" strokeWidth={1.75} aria-hidden="true" />
                Copy the folder path
              </button>
              <p id="extension-folder-path" className="studio-meta mt-2 break-all text-[10px] text-ink-muted">
                {bridge.extension_path}
              </p>
            </div>
          </>
        )}

        {note && (
          <p role="status" className="studio-meta mt-4 leading-snug text-ink-secondary">
            {note}
          </p>
        )}
      </div>
    </div>
  );
}
