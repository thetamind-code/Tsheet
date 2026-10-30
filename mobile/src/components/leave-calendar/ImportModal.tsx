import { useEffect, useRef, useState } from 'react';
import { commitImport, downloadTemplate, previewImport } from '../../lib/leaveApi';
import { LEAVE_TYPES, fullDate, partLabel, type ImportPreview, type ImportResult } from '../../lib/leaveUtils';

interface Props {
  onClose: () => void;
  onImported: (result: ImportResult) => void;
}

const msg = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

export default function ImportModal({ onClose, onImported }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  async function choose(f: File | undefined) {
    if (!f) return;
    if (!/\.xlsx$/i.test(f.name)) { setError('Choose an .xlsx file.'); return; }
    setBusy(true); setError('');
    try {
      setPreview(await previewImport(f));
      setFile(f);
    } catch (e) {
      setError(msg(e, 'Could not read the file'));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = '';
    }
  }

  async function confirm() {
    if (!file) return;
    setBusy(true); setError('');
    try {
      onImported(await commitImport(file));
    } catch (e) {
      setError(msg(e, 'Import failed'));
      setBusy(false);
    }
  }

  const reset = () => { setFile(null); setPreview(null); setError(''); };

  return (
    <div className="lc-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="lc-modal lc-wide" role="dialog" aria-modal="true" aria-labelledby="lc-imp-title">
        <h3 id="lc-imp-title">Import leaves</h3>
        <p className="lc-sub">Upload an Excel file with one leave per row. Check the preview, then import.</p>

        {!preview && (
          <>
            <div
              className={`lc-drop${over ? ' lc-over' : ''}`}
              onDragOver={(e) => { e.preventDefault(); setOver(true); }}
              onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); void choose(e.dataTransfer.files[0]); }}
            >
              <p>{busy ? 'Reading file…' : 'Drag an .xlsx file here'}</p>
              <input ref={input} type="file" accept=".xlsx" hidden onChange={(e) => void choose(e.target.files?.[0])} />
              <button type="button" className="lc-btn" disabled={busy} onClick={() => input.current?.click()}>Choose file</button>
            </div>
            <p className="lc-cols">
              Columns, first row as headers: <code>Date From</code> <code>Date To</code> <code>Leave Type</code> <code>Day Part</code> <code>Reason</code>.
              Date To, Day Part and Reason are optional. Leave Type is Annual, Sick, Casual, Comp Off or Unpaid.
              Day Part is Full, First Half or Second Half.{' '}
              <button type="button" className="lc-link" onClick={() => downloadTemplate().catch((e) => setError(msg(e, 'Download failed')))}>Download template</button>
            </p>
          </>
        )}

        {preview && (
          <>
            <div className="lc-stat">
              <span><b>{preview.ready}</b> ready</span>
              <span><b>{preview.problems}</b> with problems</span>
              <span><b>{preview.days}</b> working days</span>
            </div>
            <div className="lc-scroll">
              <table>
                <thead><tr><th>ROW</th><th>FROM</th><th>TO</th><th>TYPE</th><th>PART</th><th>DAYS</th><th>STATUS</th></tr></thead>
                <tbody>
                  {preview.rows.map((r) => (
                    <tr key={r.row}>
                      <td className="lc-mono">{r.row}</td>
                      <td>{r.from_date ? fullDate(r.from_date) : '-'}</td>
                      <td>{r.to_date ? fullDate(r.to_date) : '-'}</td>
                      <td>{r.leave_type ? LEAVE_TYPES[r.leave_type].short : '-'}</td>
                      <td>{r.error ? '-' : partLabel(r.day_part)}</td>
                      <td className="lc-mono">{r.error ? '-' : r.days}</td>
                      <td><span className={`lc-pill ${r.error ? 'lc-bad' : 'lc-ok'}`}>{r.error || 'Ready'}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="lc-note">Rows with a problem are skipped. Fix them in the file and import again if needed.</p>
          </>
        )}

        {error && <div className="lc-alert" role="alert" style={{ marginTop: 12 }}>{error}</div>}

        <div className="lc-actions">
          <button type="button" className="lc-btn" onClick={onClose}>Close</button>
          {preview && <button type="button" className="lc-btn" onClick={reset} disabled={busy}>Choose another file</button>}
          {preview && (
            <button type="button" className="lc-btn lc-primary" disabled={busy || !preview.ready} onClick={() => void confirm()}>
              {busy ? 'Importing…' : `Import ${preview.ready} leave${preview.ready === 1 ? '' : 's'}`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
