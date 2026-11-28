'use client';

import { useEffect, useRef, useState } from 'react';
import { FileSpreadsheet, FileText, MessageSquare, Paperclip, Sparkles, UploadCloud } from 'lucide-react';
import { Button, Field, Modal, Tabs } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { GST_RATES } from '@/lib/constants';
import { cn } from '@/lib/cn';
import type { RfqVendor, Quote } from '@/types/api';

type Mode = 'file' | 'text' | 'manual';

const ACCEPT = '.pdf,.xlsx,.xls,.csv,.png,.jpg,.jpeg';
const MAX_BYTES = 10 * 1024 * 1024;

export function QuoteUploadModal({
  open,
  onClose,
  rfqId,
  vendors,
  onIngested,
}: {
  open: boolean;
  onClose: () => void;
  rfqId: string;
  vendors: RfqVendor[];
  onIngested: (quote: Quote) => void;
}) {
  const { toast } = useToast();
  const inputRef = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<Mode>('file');
  const [vendorId, setVendorId] = useState(vendors[0]?.vendor_id ?? '');
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState('');
  const [manual, setManual] = useState({
    unit_price: '',
    gst_percent: '18',
    freight_cost: '',
    credit_days: '30',
    delivery_days: '7',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    if (!open) return;
    setVendorId(vendors[0]?.vendor_id ?? '');
    setFile(null);
    setText('');
    setError(null);
    setMode('file');
  }, [open, vendors]);

  function pickFile(next: File | null) {
    if (!next) return;
    if (next.size > MAX_BYTES) {
      setError('That file is larger than 10 MB. Compress it or paste the quote text instead.');
      return;
    }
    setError(null);
    setFile(next);
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (!vendorId) {
      setError('Select which vendor sent this quote.');
      return;
    }
    setSubmitting(true);
    try {
      let quote: Quote;
      if (mode === 'file') {
        if (!file) {
          setError('Choose a quotation file to upload.');
          return;
        }
        quote = await api.uploadQuote(rfqId, vendorId, file);
      } else if (mode === 'text') {
        if (text.trim().length < 10) {
          setError('Paste the vendor message so Vendora can parse it.');
          return;
        }
        quote = await api.ingestTextQuote({ rfq_id: rfqId, vendor_id: vendorId, raw_text: text.trim() });
      } else {
        quote = await api.createQuote(rfqId, {
          vendor_id: vendorId,
          unit_price: Number(manual.unit_price),
          gst_percent: Number(manual.gst_percent),
          freight_cost: Number(manual.freight_cost || 0),
          credit_days: Number(manual.credit_days || 0),
          delivery_days: Number(manual.delivery_days || 0),
        });
      }
      toast('Quote parsed', {
        variant: 'success',
        description:
          quote.anomalies.length > 0
            ? `${quote.anomalies.length} flag${quote.anomalies.length > 1 ? 's' : ''} raised · confidence ${(quote.confidence_score * 100).toFixed(0)}%`
            : `Confidence ${(quote.confidence_score * 100).toFixed(0)}%`,
      });
      onIngested(quote);
      onClose();
    } catch (err) {
      const apiError = err as ApiError;
      setError(apiError.message);
      toast('Quote ingestion failed', { variant: 'error', description: apiError.message });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add vendor quote"
      description="PDF, Excel, CSV, a photo of the quotation, or a pasted WhatsApp message."
      width="max-w-xl"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button form="quote-form" type="submit" loading={submitting} icon={Sparkles}>
            Parse & score
          </Button>
        </>
      }
    >
      <form id="quote-form" onSubmit={submit} className="space-y-4">
        {error ? (
          <div role="alert" className="rounded-control border border-danger-border bg-danger-soft px-3 py-2 text-[12px] font-medium text-danger">
            {error}
          </div>
        ) : null}

        <Field label="Vendor" htmlFor="quote-vendor" required>
          <select
            id="quote-vendor"
            value={vendorId}
            onChange={(event) => setVendorId(event.target.value)}
            className="vnd-select"
            required
          >
            <option value="">Select vendor…</option>
            {vendors.map((vendor) => (
              <option key={vendor.vendor_id} value={vendor.vendor_id}>
                {vendor.vendor_name}
              </option>
            ))}
          </select>
        </Field>

        <Tabs
          tabs={[
            { value: 'file', label: 'Upload file' },
            { value: 'text', label: 'Paste message' },
            { value: 'manual', label: 'Enter manually' },
          ]}
          value={mode}
          onChange={(value) => setMode(value as Mode)}
        />

        {mode === 'file' ? (
          <div>
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                pickFile(event.dataTransfer.files?.[0] ?? null);
              }}
              className={cn(
                'flex w-full flex-col items-center justify-center rounded-card border border-dashed px-4 py-8 text-center transition-colors',
                dragging ? 'border-accent bg-accent-soft' : 'border-border bg-canvas hover:border-ink-muted',
              )}
            >
              {file ? (
                <>
                  <FileText size={20} className="text-accent" aria-hidden />
                  <p className="mt-2 text-[13px] font-medium text-ink">{file.name}</p>
                  <p className="vnd-num text-[11px] text-ink-muted">
                    {(file.size / 1024).toFixed(0)} KB · click to replace
                  </p>
                </>
              ) : (
                <>
                  <UploadCloud size={20} className="text-ink-muted" aria-hidden />
                  <p className="mt-2 text-[13px] font-medium text-ink">Drop a quotation or click to browse</p>
                  <p className="text-[11px] text-ink-muted">PDF, XLSX, CSV, PNG, JPG · max 10 MB</p>
                </>
              )}
            </button>
            <input
              ref={inputRef}
              type="file"
              accept={ACCEPT}
              className="hidden"
              onChange={(event) => pickFile(event.target.files?.[0] ?? null)}
            />
            <div className="mt-2 flex items-center gap-3 text-[11px] text-ink-muted">
              <span className="inline-flex items-center gap-1">
                <FileSpreadsheet size={12} aria-hidden /> Excel
              </span>
              <span className="inline-flex items-center gap-1">
                <Paperclip size={12} aria-hidden /> PDF
              </span>
              <span className="inline-flex items-center gap-1">
                <MessageSquare size={12} aria-hidden /> WhatsApp screenshot
              </span>
            </div>
          </div>
        ) : null}

        {mode === 'text' ? (
          <Field
            label="Vendor message"
            htmlFor="raw_text"
            hint="Vendora extracts unit price, freight, GST, credit days and delivery time from free text."
          >
            <textarea
              id="raw_text"
              rows={7}
              value={text}
              onChange={(event) => setText(event.target.value)}
              className="vnd-textarea font-mono text-[12px]"
              placeholder={'Hi, for 1000 nos MS angle we can do Rs 78.50 per pc + 18% GST, freight 4500 extra. Delivery 8 days, payment 30 days credit.'}
            />
          </Field>
        ) : null}

        {mode === 'manual' ? (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Unit price" htmlFor="unit_price" required>
              <input
                id="unit_price"
                type="number"
                step="0.01"
                min={0}
                required
                value={manual.unit_price}
                onChange={(event) => setManual({ ...manual, unit_price: event.target.value })}
                className="vnd-input font-mono tabular-nums"
              />
            </Field>
            <Field label="GST %" htmlFor="gst_percent">
              <select
                id="gst_percent"
                value={manual.gst_percent}
                onChange={(event) => setManual({ ...manual, gst_percent: event.target.value })}
                className="vnd-select"
              >
                {GST_RATES.map((rate) => (
                  <option key={rate} value={rate}>
                    {rate}%
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Freight" htmlFor="freight_cost">
              <input
                id="freight_cost"
                type="number"
                step="0.01"
                min={0}
                value={manual.freight_cost}
                onChange={(event) => setManual({ ...manual, freight_cost: event.target.value })}
                className="vnd-input font-mono tabular-nums"
                placeholder="0"
              />
            </Field>
            <Field label="Credit days" htmlFor="credit_days">
              <input
                id="credit_days"
                type="number"
                min={0}
                max={180}
                value={manual.credit_days}
                onChange={(event) => setManual({ ...manual, credit_days: event.target.value })}
                className="vnd-input font-mono tabular-nums"
              />
            </Field>
            <Field label="Delivery days" htmlFor="delivery_days" className="col-span-2">
              <input
                id="delivery_days"
                type="number"
                min={0}
                max={365}
                value={manual.delivery_days}
                onChange={(event) => setManual({ ...manual, delivery_days: event.target.value })}
                className="vnd-input font-mono tabular-nums"
              />
            </Field>
          </div>
        ) : null}
      </form>
    </Modal>
  );
}
