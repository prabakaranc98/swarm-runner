"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { saveRunNotes } from "@/lib/lab-api";

export function NotesField({
  runId,
  initialNotes,
  onSaved,
}: {
  runId: string;
  initialNotes: string;
  onSaved?: (notes: string) => void;
}) {
  const [notes, setNotes] = useState(initialNotes);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function handleSave() {
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      const record = await saveRunNotes(runId, notes);
      setNotes(record.notes);
      setSaved(true);
      onSaved?.(record.notes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save notes.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={`notes-${runId}`}>What we saw</Label>
      <Textarea
        id={`notes-${runId}`}
        value={notes}
        maxLength={2000}
        placeholder="Convention locked on pelo after round 4. Two agents kept inventing names."
        onChange={(event) => {
          setNotes(event.target.value);
          setSaved(false);
        }}
      />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" onClick={handleSave} disabled={saving}>
          {saving ? "Saving…" : "Save notes"}
        </Button>
        {saved ? (
          <span className="text-xs text-muted-foreground">Saved with this run.</span>
        ) : null}
        {error ? <span className="text-xs text-destructive">{error}</span> : null}
      </div>
    </div>
  );
}
