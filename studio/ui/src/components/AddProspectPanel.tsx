import { useRef, useState } from "react";
import { FileText, Loader2, Upload, UserPlus, X } from "lucide-react";
import {
  addProspect,
  importBookingMessage,
  importLeadsCsv,
  type CsvImportResult,
  type ProspectInput,
} from "@/lib/api";
import { useModalFocus } from "@/lib/modalFocus";
import { cn } from "@/lib/utils";

/**
 * Add a prospect by hand, from a pasted website booking, or from a list.
 *
 * Leads used to arrive one way only, captured from LinkedIn by the bridge.
 * Selling through the studio means they also arrive by hand, as a booking a
 * person sent over chat, and as a partner's list of a competitor's customers.
 * This is the one place to put any of the three in, so the stream is the whole
 * pipeline and not just what LinkedIn gave. It writes through the same routes
 * the server validates, and asks the list to refresh after each save.
 */

type Mode = "one" | "booking" | "csv";

const MODES: { key: Mode; label: string }[] = [
  { key: "one", label: "One prospect" },
  { key: "booking", label: "Paste a booking" },
  { key: "csv", label: "Import a list" },
];

// The by-hand fields, in the order they read. Name is required and handled on
// its own; the rest are optional and sent only when filled.
const FIELDS: { key: keyof ProspectInput; label: string; placeholder?: string }[] = [
  { key: "company", label: "Company" },
  { key: "phone", label: "Phone" },
  { key: "email", label: "Email" },
  { key: "city", label: "City" },
  { key: "industry", label: "Industry / what they sell" },
  { key: "interest", label: "Interest" },
  { key: "contact_channel", label: "Reach them on" },
  { key: "preferred_time", label: "Best time to reach" },
];

const inputClass =
  "w-full rounded-md border border-edge bg-ink px-2.5 py-1.5 text-[12px] text-ink-primary placeholder:text-ink-muted focus:border-edge-strong focus:outline-none";
const labelClass = "studio-meta mb-1 block text-[10px]";
const primaryButton =
  "flex items-center gap-1.5 rounded-md bg-signal-orange px-3 py-1.5 text-[12px] font-medium text-on-signal transition-[filter] hover:brightness-110 disabled:opacity-40";

function messageFrom(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

export function AddProspectPanel({ onClose, onChanged }: { onClose: () => void; onChanged: () => void }) {
  const panelRef = useRef<HTMLDivElement>(null);
  useModalFocus(panelRef, true, onClose);

  const [mode, setMode] = useState<Mode>("one");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  // One prospect by hand.
  const [one, setOne] = useState<ProspectInput>({ name: "" });
  const [notes, setNotes] = useState("");

  // A pasted booking message.
  const [bookingText, setBookingText] = useState("");
  const [bookingChannel, setBookingChannel] = useState("");

  // A pasted or uploaded list.
  const [csvText, setCsvText] = useState("");
  const [csvSource, setCsvSource] = useState("");
  const [csvInterest, setCsvInterest] = useState("");
  const [csvIndustry, setCsvIndustry] = useState("");
  const [csvResult, setCsvResult] = useState<CsvImportResult | null>(null);

  function switchMode(next: Mode) {
    setMode(next);
    setError(null);
    setDone(null);
    setCsvResult(null);
  }

  async function submitOne(event: React.FormEvent) {
    event.preventDefault();
    const name = (one.name ?? "").trim();
    if (!name) {
      setError("A prospect needs a name.");
      return;
    }
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const payload: ProspectInput = { name };
      for (const field of FIELDS) {
        const value = one[field.key];
        if (typeof value === "string" && value.trim()) {
          payload[field.key] = value.trim();
        }
      }
      if (notes.trim()) payload.notes = notes.trim();
      await addProspect(payload);
      setDone(`Saved ${name}.`);
      setOne({ name: "" });
      setNotes("");
      onChanged();
    } catch (caught) {
      setError(messageFrom(caught, "That prospect could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  async function submitBooking(event: React.FormEvent) {
    event.preventDefault();
    if (!bookingText.trim()) {
      setError("Paste the booking message first.");
      return;
    }
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await importBookingMessage(bookingText.trim(), bookingChannel.trim() || undefined);
      setDone("Saved the booking.");
      setBookingText("");
      onChanged();
    } catch (caught) {
      setError(messageFrom(caught, "That message could not be read as a booking."));
    } finally {
      setBusy(false);
    }
  }

  async function onFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setError(null);
    setCsvResult(null);
    try {
      setCsvText(await file.text());
    } catch {
      setError("That file could not be read.");
    }
  }

  async function submitCsv(event: React.FormEvent) {
    event.preventDefault();
    if (!csvText.trim()) {
      setError("Choose a CSV file or paste the rows first.");
      return;
    }
    setBusy(true);
    setError(null);
    setDone(null);
    setCsvResult(null);
    try {
      const result = await importLeadsCsv(csvText, {
        source: csvSource.trim() || undefined,
        interest: csvInterest.trim() || undefined,
        industry: csvIndustry.trim() || undefined,
      });
      setCsvResult(result);
      onChanged();
    } catch (caught) {
      setError(messageFrom(caught, "That list could not be imported."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-canvas/60 p-4" onClick={onClose}>
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="Add a prospect"
        onClick={(event) => event.stopPropagation()}
        className="flex max-h-[85vh] w-full max-w-[52ch] flex-col rounded-lg border border-edge bg-raised shadow-2xl"
      >
        <div className="flex shrink-0 items-center gap-2 border-b border-edge px-5 py-3">
          <UserPlus className="size-4 text-ink-secondary" strokeWidth={1.75} aria-hidden="true" />
          <p className="studio-label flex-1">Add a prospect</p>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close add a prospect"
            className="grid size-7 place-items-center rounded-md text-ink-muted transition-colors hover:bg-soft hover:text-ink-primary"
          >
            <X className="size-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>

        <div className="flex shrink-0 gap-1 border-b border-edge px-5 py-2">
          {MODES.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => switchMode(item.key)}
              aria-pressed={mode === item.key}
              className={cn(
                "rounded-md px-2.5 py-1 text-[11px] transition-colors",
                mode === item.key ? "bg-soft text-ink-primary" : "text-ink-muted hover:text-ink-secondary",
              )}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {mode === "one" && (
            <form onSubmit={submitOne} className="flex flex-col gap-3">
              <div>
                <label className={labelClass} htmlFor="prospect-name">
                  Name
                </label>
                <input
                  id="prospect-name"
                  className={inputClass}
                  value={one.name}
                  onChange={(event) => setOne((prev) => ({ ...prev, name: event.target.value }))}
                  placeholder="Full name"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                {FIELDS.map((field) => (
                  <div key={field.key}>
                    <label className={labelClass} htmlFor={`prospect-${field.key}`}>
                      {field.label}
                    </label>
                    <input
                      id={`prospect-${field.key}`}
                      className={inputClass}
                      value={(one[field.key] as string | undefined) ?? ""}
                      onChange={(event) => setOne((prev) => ({ ...prev, [field.key]: event.target.value }))}
                      placeholder={field.placeholder}
                    />
                  </div>
                ))}
              </div>
              <div>
                <label className={labelClass} htmlFor="prospect-notes">
                  Notes
                </label>
                <textarea
                  id="prospect-notes"
                  className={cn(inputClass, "min-h-[56px] resize-y")}
                  value={notes}
                  onChange={(event) => setNotes(event.target.value)}
                  placeholder="Anything worth keeping about them"
                />
              </div>
              <div className="flex items-center gap-3">
                <button type="submit" disabled={busy} className={primaryButton}>
                  {busy ? <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> : null}
                  Save prospect
                </button>
                <p className="studio-meta text-[10px] text-ink-muted">RECORDED AS A MANUAL ENTRY</p>
              </div>
            </form>
          )}

          {mode === "booking" && (
            <form onSubmit={submitBooking} className="flex flex-col gap-3">
              <p className="text-[12px] leading-relaxed text-ink-secondary">
                The website sends a booking over chat or email and keeps nothing itself. Paste the
                message here and the studio reads it into a prospect.
              </p>
              <div>
                <label className={labelClass} htmlFor="booking-text">
                  The booking message
                </label>
                <textarea
                  id="booking-text"
                  className={cn(inputClass, "min-h-[140px] resize-y font-mono")}
                  value={bookingText}
                  onChange={(event) => setBookingText(event.target.value)}
                  placeholder={"Namaste, I would like a demonstration of ...\n\nName: ...\nCompany: ...\nPhone: ..."}
                />
              </div>
              <div>
                <label className={labelClass} htmlFor="booking-channel">
                  Arrived on (optional)
                </label>
                <input
                  id="booking-channel"
                  className={inputClass}
                  value={bookingChannel}
                  onChange={(event) => setBookingChannel(event.target.value)}
                  placeholder="WhatsApp, email ..."
                />
              </div>
              <button type="submit" disabled={busy} className={primaryButton}>
                {busy ? <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> : <FileText className="size-3.5" strokeWidth={1.75} aria-hidden="true" />}
                Read the booking
              </button>
            </form>
          )}

          {mode === "csv" && (
            <form onSubmit={submitCsv} className="flex flex-col gap-3">
              <p className="text-[12px] leading-relaxed text-ink-secondary">
                Import a list of firms, such as a partner&rsquo;s. Columns headed Name, Company,
                Phone, Email, City and the like are matched; anything else is left out. A row with
                no name is reported, not saved.
              </p>
              <div>
                <label className={labelClass} htmlFor="csv-file">
                  Choose a CSV file
                </label>
                <input id="csv-file" type="file" accept=".csv,.tsv,text/csv,text/plain" onChange={onFile} className={cn(inputClass, "py-1")} />
              </div>
              <div>
                <label className={labelClass} htmlFor="csv-text">
                  Or paste the rows
                </label>
                <textarea
                  id="csv-text"
                  className={cn(inputClass, "min-h-[100px] resize-y font-mono")}
                  value={csvText}
                  onChange={(event) => setCsvText(event.target.value)}
                  placeholder={"Name,Company,Phone,City\nAsha,Beta Signs,98765 43210,Rajkot"}
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className={labelClass} htmlFor="csv-source">
                    Source
                  </label>
                  <input id="csv-source" className={inputClass} value={csvSource} onChange={(event) => setCsvSource(event.target.value)} placeholder="competitor_list" />
                </div>
                <div>
                  <label className={labelClass} htmlFor="csv-interest">
                    Tag interest
                  </label>
                  <input id="csv-interest" className={inputClass} value={csvInterest} onChange={(event) => setCsvInterest(event.target.value)} placeholder="optional" />
                </div>
                <div>
                  <label className={labelClass} htmlFor="csv-industry">
                    Tag industry
                  </label>
                  <input id="csv-industry" className={inputClass} value={csvIndustry} onChange={(event) => setCsvIndustry(event.target.value)} placeholder="optional" />
                </div>
              </div>
              <button type="submit" disabled={busy} className={primaryButton}>
                {busy ? <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> : <Upload className="size-3.5" strokeWidth={1.75} aria-hidden="true" />}
                Import the list
              </button>
              {csvResult && (
                <div className="rounded-md border border-edge bg-ink px-3 py-2">
                  <p className="text-[12px] text-ink-primary">
                    Added {csvResult.added}, merged {csvResult.updated} already here.
                  </p>
                  {csvResult.skipped.length > 0 && (
                    <p className="studio-meta mt-1 text-[10px] text-ink-muted">
                      {csvResult.skipped.length} ROW{csvResult.skipped.length === 1 ? "" : "S"} WITHOUT A NAME WERE SKIPPED
                      {" (" + csvResult.skipped.slice(0, 8).map((s) => s.row).join(", ") + (csvResult.skipped.length > 8 ? ", ..." : "") + ")"}
                    </p>
                  )}
                </div>
              )}
            </form>
          )}

          {error && (
            <p role="alert" className="mt-3 text-[12px] leading-snug text-signal-orange">
              {error}
            </p>
          )}
          {done && !error && (
            <p role="status" className="studio-meta mt-3 text-[10px] text-ink-secondary">
              {done.toUpperCase()}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
