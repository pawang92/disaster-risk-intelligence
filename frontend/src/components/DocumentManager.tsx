import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { AlertCircle, CheckCircle2, Clock3, FileUp, LoaderCircle, RefreshCw, RotateCcw, Trash2 } from 'lucide-react';
import { api, type RagDocument } from '../api';
import './document-manager.css';
import './document-manager-actions.css';

export function DocumentManager() {
  const [documents, setDocuments] = useState<RagDocument[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [district, setDistrict] = useState('Mumbai Suburban');
  const [disasterType, setDisasterType] = useState('flood');
  const [ocr, setOcr] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    try {
      const result = await api<{ documents: RagDocument[] }>('/rag/documents');
      setDocuments(result.documents);
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Document service is unavailable');
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!documents.some((item) => item.status === 'queued' || item.status === 'processing')) return;
    const timer = window.setInterval(() => void refresh(), 2500);
    return () => window.clearInterval(timer);
  }, [documents, refresh]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    setBusy(true);
    setError('');
    setMessage('Uploading and queueing document…');
    const form = new FormData();
    form.set('file', file);
    form.set('district', district);
    form.set('disaster_type', disasterType);
    form.set('ocr', String(ocr));
    try {
      const accepted = await api<{ job_id: string; document_id: string }>('/rag/documents', { method: 'POST', body: form });
      setMessage(`Ingestion job ${accepted.job_id.slice(0, 8)} queued.`);
      setFile(null);
      const input = document.getElementById('rag-pdf-input') as HTMLInputElement | null;
      if (input) input.value = '';
      await refresh();
      window.setTimeout(() => void refresh(), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed');
      setMessage('');
    } finally {
      setBusy(false);
    }
  }

  async function reprocess(documentId: string) {
    setError('');
    try {
      await api(`/rag/documents/${documentId}/reprocess?ocr=${ocr}`, { method: 'POST' });
      await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : 'Reprocessing could not be started'); }
  }

  async function remove(documentId: string, filename: string) {
    if (!window.confirm(`Delete ${filename} and remove its indexed chunks?`)) return;
    setError('');
    try {
      await api(`/rag/documents/${documentId}`, { method: 'DELETE' });
      await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : 'Document could not be deleted'); }
  }

  return <article className="panel rag-document-panel">
    <div className="panel-heading">
      <div><div className="panel-overline">KNOWLEDGE BASE</div><h2>Guidance documents</h2></div>
      <button className="text-action" type="button" onClick={() => void refresh()} disabled={busy}><RefreshCw size={14} />Refresh</button>
    </div>
    <div className="rag-document-content">
      <form className="rag-upload-form" onSubmit={submit}>
        <label className="rag-file-input"><FileUp size={17} /><span>{file?.name || 'Choose a PDF to index'}</span><input id="rag-pdf-input" type="file" accept="application/pdf,.pdf" onChange={(event) => setFile(event.target.files?.[0] ?? null)} /></label>
        <div className="rag-form-row">
          <label>District<input value={district} maxLength={100} onChange={(event) => setDistrict(event.target.value)} /></label>
          <label>Hazard<select value={disasterType} onChange={(event) => setDisasterType(event.target.value)}><option value="flood">Flood</option><option value="cyclone">Cyclone</option><option value="landslide">Landslide</option><option value="earthquake">Earthquake</option><option value="general">General</option></select></label>
        </div>
        <label className="rag-ocr-option"><input type="checkbox" checked={ocr} onChange={(event) => setOcr(event.target.checked)} />Run OCR for scanned pages</label>
        <button className="button-strong rag-submit" disabled={!file || busy}><FileUp size={14} />{busy ? 'Queueing…' : 'Upload and index'}</button>
        {message && <div className="rag-status-message"><Clock3 size={14} />{message}</div>}
        {error && <div className="rag-error-message"><AlertCircle size={14} />{error}</div>}
        <small>PDF only. OCR requires the worker’s Tesseract and Poppler dependencies.</small>
      </form>
      <div className="rag-document-list">
        <div className="rag-list-heading"><span>INDEXED SOURCES</span><b>{documents.length}</b></div>
        {!documents.length && <div className="rag-empty">Upload a plan or guidance document to ground AI answers in your source material.</div>}
        {documents.slice(0, 8).map((item) => <div className="rag-document-row" key={item.document_id}>
          <span className={`rag-doc-status rag-doc-${item.status}`}>{item.status === 'ready' ? <CheckCircle2 size={14} /> : item.status === 'failed' ? <AlertCircle size={14} /> : <LoaderCircle size={14} className={item.status === 'processing' ? 'spin' : ''} />}</span>
          <div><b title={item.filename}>{item.filename}</b><small>{item.metadata.district || 'All districts'} · {item.metadata.disaster_type || 'General'} · {new Date(item.created_at).toLocaleDateString()}</small>{item.error && <small className="rag-row-error">{item.error}</small>}</div>
          <span className="rag-document-state">{item.status}</span>
          {item.status === 'failed' && <button className="rag-row-action" title="Reprocess document" onClick={() => void reprocess(item.document_id)}><RotateCcw size={13} /></button>}
          <button className="rag-row-action rag-delete-action" title="Delete document and indexed passages" onClick={() => void remove(item.document_id, item.filename)}><Trash2 size={13} /></button>
        </div>)}
      </div>
    </div>
  </article>;
}
