'use client';

import { useState } from 'react';
import { Bot, Mic, MicOff, PhoneOff, Volume2 } from 'lucide-react';
import { Button, Field, StatusPill } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import {
  CONFERENCE_STATUS_LABELS,
  PARTICIPANT_LABELS,
  PARTICIPANT_STATUS_LABELS,
  secondsUntil,
} from '@/lib/voice';
import type { VoiceCall } from '@/types/voice';

const LIVE_STATUSES = new Set(['CREATED', 'VENDOR_ON_HOLD', 'CALLING_BUYER', 'BUYER_JOINED', 'ACTIVE']);

/**
 * Bridge status and controls for one call. The vendor must stay on the bridge (on hold)
 * while the buyer is dialled — this panel shows that explicitly so nobody has to guess.
 */
export function ConferencePanel({
  call,
  canAct,
  onChanged,
}: {
  call: VoiceCall;
  canAct: boolean;
  onChanged: () => void | Promise<void>;
}) {
  const { toast } = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [speech, setSpeech] = useState('');
  const conference = call.conference;

  if (!conference) {
    return (
      <p className="text-[13px] text-ink-secondary">
        No bridge yet. One is created when the vendor has quoted and the AI moves them to hold.
      </p>
    );
  }

  const live = LIVE_STATUSES.has(conference.status);
  const holdLeft = secondsUntil(conference.hold_deadline_at);

  async function run(action: string, fn: () => Promise<unknown>, success: string) {
    setBusy(action);
    try {
      await fn();
      toast(success, { variant: 'success' });
      await onChanged();
    } catch (err) {
      toast('Action failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill
          label={CONFERENCE_STATUS_LABELS[conference.status] ?? conference.status}
          tone={conference.status === 'ACTIVE' ? 'success' : conference.status === 'FAILED' ? 'danger' : 'accent'}
        />
        {conference.status === 'VENDOR_ON_HOLD' && holdLeft !== null ? (
          <span className="vnd-num text-[12px] text-warning">vendor has been holding for up to {holdLeft}s more</span>
        ) : null}
        {conference.provider_conference_id ? (
          <span className="vnd-num text-[11px] text-ink-muted">bridge {conference.provider_conference_id}</span>
        ) : null}
      </div>

      <ul className="divide-y divide-border rounded-control border border-border">
        {call.participants.length === 0 ? (
          <li className="px-3 py-2 text-[13px] text-ink-secondary">No participants yet.</li>
        ) : (
          call.participants.map((participant) => (
            <li key={participant.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
              <div className="flex items-center gap-2">
                <span className="text-[13px] font-medium text-ink">
                  {PARTICIPANT_LABELS[participant.type] ?? participant.type}
                </span>
                {participant.phone_masked ? (
                  <span className="vnd-num text-[12px] text-ink-muted">{participant.phone_masked}</span>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {participant.is_on_hold ? <StatusPill label="On hold" tone="warning" /> : null}
                {participant.is_muted ? <StatusPill label="Muted" tone="neutral" /> : null}
                <StatusPill
                  label={PARTICIPANT_STATUS_LABELS[participant.status] ?? participant.status}
                  tone={
                    participant.status === 'CONNECTED'
                      ? 'success'
                      : participant.status === 'FAILED'
                        ? 'danger'
                        : participant.status === 'ON_HOLD'
                          ? 'warning'
                          : 'neutral'
                  }
                />
                <span className="vnd-num text-[11px] text-ink-muted">
                  {participant.connected_at ? formatDateTime(participant.connected_at) : 'not connected'}
                </span>
              </div>
            </li>
          ))
        )}
      </ul>

      {canAct && live ? (
        <div className="space-y-3 border-t border-border pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              icon={Bot}
              loading={busy === 'ai-enable'}
              onClick={() =>
                void run(
                  'ai-enable',
                  () => api.voice.setConferenceAi(conference.id, { enabled: !conference.ai_enabled }),
                  conference.ai_enabled ? 'AI removed from the bridge' : 'AI added to the bridge',
                )
              }
            >
              {conference.ai_enabled ? 'Remove AI' : 'Add AI'}
            </Button>
            <Button
              variant="secondary"
              icon={conference.ai_muted ? Mic : MicOff}
              loading={busy === 'ai-mute'}
              disabled={!conference.ai_enabled}
              onClick={() =>
                void run(
                  'ai-mute',
                  () => api.voice.setConferenceAi(conference.id, { muted: !conference.ai_muted }),
                  conference.ai_muted ? 'AI unmuted' : 'AI muted',
                )
              }
            >
              {conference.ai_muted ? 'Unmute AI' : 'Mute AI'}
            </Button>
            <Button
              variant="danger"
              icon={PhoneOff}
              loading={busy === 'end'}
              onClick={() =>
                void run('end', () => api.voice.endConference(conference.id), 'Conference ended')
              }
            >
              End conference
            </Button>
          </div>
          <Field label="Say something on the bridge" hint="The AI speaks this to everyone on the call." htmlFor="ai-speak">
            <div className="flex gap-2">
              <input
                id="ai-speak"
                className="vnd-input flex-1"
                value={speech}
                onChange={(event) => setSpeech(event.target.value)}
                maxLength={1000}
                placeholder="e.g. Please confirm the delivery date in writing."
              />
              <Button
                variant="secondary"
                icon={Volume2}
                loading={busy === 'speak'}
                disabled={!speech.trim() || !conference.ai_enabled}
                onClick={() =>
                  void run(
                    'speak',
                    async () => {
                      await api.voice.speakInConference(conference.id, speech.trim());
                      setSpeech('');
                    },
                    'AI spoke on the bridge',
                  )
                }
              >
                Speak
              </Button>
            </div>
          </Field>
        </div>
      ) : null}
    </div>
  );
}
