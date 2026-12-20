import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Activity, ArrowDownToLine, ArrowRight, Box, Check, ChevronRight, Cpu, Database, FileText, FlaskConical, FolderPlus, Layers3, LayoutDashboard, LoaderCircle, LockKeyhole, LogOut, Play, Plus, Radio, Settings2, Sparkles, Terminal, Trash2, UploadCloud, X } from 'lucide-react';
import { api, ApiError, json, type Document, type Job, type Metric, type Project, type Session } from './api';
import './styles.css';

type Page = 'Overview' | 'Dataset' | 'Training' | 'Models' | 'Playground' | 'Settings';
const pages = [
  { name: 'Overview', icon: LayoutDashboard }, { name: 'Dataset', icon: Database },
  { name: 'Training', icon: Activity }, { name: 'Models', icon: Box },
  { name: 'Playground', icon: FlaskConical }, { name: 'Settings', icon: Settings2 },
] as const;
const active = (job: Job) => ['queued', 'running'].includes(job.status);
const number = (n: number) => new Intl.NumberFormat().format(n);
const short = (id: string) => id.slice(0, 8);
const date = (timestamp: number) => new Date(timestamp * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });

function Badge({ state }: { state: string }) {
  return <span className={`badge ${state}`}><span />{state}</span>;
}

function Empty({ title, text, action }: { title: string; text: string; action?: React.ReactNode }) {
  return <div className="empty"><Layers3 size={30} strokeWidth={1.4} /><h3>{title}</h3><p>{text}</p>{action}</div>;
}

function Modal({ title, children, close }: { title: string; children: React.ReactNode; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return <dialog ref={dialog} onCancel={event => { event.preventDefault(); close(); }}>
    <div className="modal-heading"><h2>{title}</h2><button className="icon-button" onClick={close} aria-label="Close dialog"><X size={20} /></button></div>{children}
  </dialog>;
}

function LossChart({ metrics }: { metrics: Metric[] }) {
  if (!metrics.length) return <div className="chart-empty"><Activity size={22} /><p>Loss values appear when training starts.</p></div>;
  const low = Math.min(...metrics.map(m => m.loss));
  const high = Math.max(...metrics.map(m => m.loss));
  const range = high - low || 1;
  const points = metrics.map((m, i) => `${45 + i / Math.max(metrics.length - 1, 1) * 640},${165 - (m.loss - low) / range * 130}`).join(' ');
  return <><svg className="chart" viewBox="0 0 720 200" role="img" aria-label={`Training loss: ${metrics.length} recorded steps; latest ${metrics.at(-1)!.loss.toFixed(4)}`}>
    {[35, 100, 165].map((y, i) => <g key={y}><line x1="45" x2="690" y1={y} y2={y} /><text x="0" y={y + 4}>{(high - i * (high - low) / 2).toFixed(2)}</text></g>)}
    <polyline points={points} fill="none" stroke="var(--accent)" strokeWidth="2.5" />
    <text x="45" y="193">Step 1</text><text x="625" y="193">Step {metrics.at(-1)!.step}</text>
  </svg><p className="hint">Training loss measures fit to your dataset. Evaluate quality with unseen prompts.</p></>;
}

function Login({ onLogin }: { onLogin: (session: Session) => void }) {
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return <main className="login-page"><section className="login-story"><div className="brand"><span className="brand-icon"><Layers3 /></span>Local Model Studio</div>
    <div><span className="eyebrow">YOUR DATA. YOUR INTELLIGENCE.</span><h1>A model that<br />feels like yours.</h1><p>Turn your knowledge into a language model.<br />Train locally. Take it anywhere.</p><div className="login-pipeline"><Database /><span /><Cpu /><span /><Box /></div></div>
    <small>PRIVATE BY DESIGN · BUILT FOR LOCAL COMPUTE</small></section>
    <section className="login-form"><div className="login-form-inner"><LockKeyhole className="accent" size={28} /><h2>Welcome to your studio</h2><p>Sign in to your private training workspace.</p>
      <form onSubmit={async event => { event.preventDefault(); setBusy(true); setError(''); try { await api('/login', json('POST', { password })); onLogin(await api<Session>('/session')); } catch (e) { setError((e as Error).message); } finally { setBusy(false); } }}>
        <label>Workspace password<input autoFocus type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></label>
        {error && <div role="alert" className="error-inline">{error}</div>}
        <button className="primary wide" disabled={busy}>{busy ? <LoaderCircle className="spin" size={18} /> : <ArrowRight size={18} />}Enter workspace</button>
      </form><p className="hint">Use the administrator password configured for this installation.</p></div></section>
  </main>;
}

function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [checking, setChecking] = useState(true);
  const [page, setPage] = useState<Page>('Overview');
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState('');
  const [documents, setDocuments] = useState<Document[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [models, setModels] = useState<Job[]>([]);
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const [projectName, setProjectName] = useState('');
  const [editing, setEditing] = useState<Document | null>(null);
  const [deleting, setDeleting] = useState<Document | null>(null);
  const [trainConfig, setTrainConfig] = useState({ base_model: '', epochs: 1, learning_rate: 0.0002, block_size: 256, offline: false });
  const [selectedModel, setSelectedModel] = useState('');
  const [prompt, setPrompt] = useState('');
  const [maxTokens, setMaxTokens] = useState(128);
  const [generationId, setGenerationId] = useState('');
  const [search, setSearch] = useState('');
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const authenticated = !!session;
  const project = projects.find(p => p.id === projectId);
  const trainJobs = jobs.filter(j => j.kind === 'train');
  const readyDocuments = documents.filter(d => d.state === 'ready' && d.characters > 0);
  const generation = jobs.find(j => j.id === generationId) || jobs.find(j => j.kind === 'generate');

  const handleError = useCallback((e: unknown) => {
    if (e instanceof ApiError && e.status === 401) setSession(null);
    setError(e instanceof Error ? e.message : 'An unexpected error occurred.');
  }, []);

  useEffect(() => {
    api<Session>('/session').then(setSession).catch(e => { if (!(e instanceof ApiError && e.status === 401)) handleError(e); }).finally(() => setChecking(false));
  }, [handleError]);

  useEffect(() => {
    if (!authenticated) return;
    let cancelled = false;
    api<Project[]>('/projects').then(rows => {
      if (cancelled) return;
      setProjects(rows); setProjectId(current => current || rows[0]?.id || '');
    }).catch(handleError);
    return () => { cancelled = true; };
  }, [authenticated, handleError]);

  const refresh = useCallback(async () => {
    if (!projectId) return;
    const [docs, runs, exports] = await Promise.all([api<Document[]>(`/projects/${projectId}/documents`), api<Job[]>(`/projects/${projectId}/jobs`), api<Job[]>(`/projects/${projectId}/models`)]);
    setDocuments(docs); setJobs(runs); setModels(exports);
  }, [projectId]);

  useEffect(() => {
    if (!authenticated || !projectId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    setDocuments([]); setJobs([]); setModels([]); setMetrics([]); setSelectedModel(''); setGenerationId('');
    const poll = async () => {
      try {
        const [docs, runs, currentSession, exports] = await Promise.all([
          api<Document[]>(`/projects/${projectId}/documents`), api<Job[]>(`/projects/${projectId}/jobs`), api<Session>('/session'),
          api<Job[]>(`/projects/${projectId}/models`),
        ]);
        if (cancelled) return;
        setDocuments(docs); setJobs(runs); setSession(currentSession); setModels(exports);
        const latest = runs.find(j => j.kind === 'train');
        if (latest) { const values = await api<Metric[]>(`/jobs/${latest.id}/metrics`); if (!cancelled) setMetrics(values); }
      } catch (e) { if (!cancelled) handleError(e); }
      finally { if (!cancelled) timer = setTimeout(poll, 2500); }
    };
    void poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [authenticated, projectId, handleError]);

  useEffect(() => {
    if (session?.models.length) setTrainConfig(current => ({ ...current, base_model: current.base_model || session.models[0] }));
  }, [session?.models.join(',')]);

  useEffect(() => { if (!notice) return; const timer = setTimeout(() => setNotice(''), 5000); return () => clearTimeout(timer); }, [notice]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError('');
    try { await action(); } catch (e) { handleError(e); } finally { setBusy(false); }
  }

  async function upload(files: File[]) {
    if (!projectId || busy || !files.length) return;
    await run(async () => {
      let count = 0;
      const failures: string[] = [];
      for (const file of files) {
        if (file.size > 20 * 1024 * 1024) { failures.push(`${file.name}: exceeds 20 MB`); continue; }
        try { await api(`/projects/${projectId}/documents?name=${encodeURIComponent(file.name)}`, { method: 'POST', body: file }); count++; }
        catch (e) { if (e instanceof ApiError && e.status === 401) throw e; failures.push(`${file.name}: ${(e as Error).message}`); }
      }
      await refresh();
      if (count) setNotice(`${count} file${count === 1 ? '' : 's'} queued for extraction.`);
      if (failures.length) setError(failures.join(' · '));
    });
  }

  const cancelJob = (job: Job) => run(async () => { await api(`/jobs/${job.id}/cancel`, json('POST')); await refresh(); setNotice('Cancellation requested.'); });

  function jobRows(rows: Job[]) {
    return rows.length ? <div className="job-list">{rows.map(job => <div className="job-row" key={job.id}>
      <div className={`job-icon ${job.kind}`}><span>{job.kind === 'train' ? <Cpu size={19} /> : job.kind === 'extract' ? <FileText size={19} /> : <Sparkles size={19} />}</span></div>
      <div className="job-description"><strong>{job.kind === 'train' ? 'Model fine-tuning' : job.kind === 'extract' ? 'Document extraction' : 'Text generation'} <code>#{short(job.id)}</code></strong>
        <p>{job.error || job.message || 'Waiting for available compute'}</p>
        {active(job) && <progress max="1" value={job.progress} aria-label="Job progress" />}</div>
      <div className="job-meta"><Badge state={job.cancel && active(job) ? 'cancelling' : job.status} /><small>{date(job.created)}</small></div>
      {active(job) && <button className="icon-button" aria-label={`Cancel job ${short(job.id)}`} disabled={busy || !!job.cancel} onClick={() => void cancelJob(job)}><X size={17} /></button>}
    </div>)}</div> : <Empty title="No runs yet" text="Your extraction, training, and generation jobs will appear here." />;
  }

  if (checking) return <div className="loading-page"><LoaderCircle className="spin" /><p>Opening your studio…</p></div>;
  if (!session) return <Login onLogin={value => { setSession(value); setError(''); }} />;

  return <div className="app-shell">
    <aside className="sidebar"><a className="brand" href="#" onClick={() => setPage('Overview')}><span className="brand-icon"><Layers3 size={22} /></span><span>Local Model<span className="brand-sub">STUDIO</span></span></a>
      <div className="workspace-picker"><label htmlFor="project-picker">WORKSPACE</label><select id="project-picker" value={projectId} disabled={busy} onChange={e => { setProjectId(e.target.value); setError(''); }}>
        {!projects.length && <option value="">No projects yet</option>}{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select><button className="add-project" onClick={() => setCreating(true)}><Plus size={14} /> New project</button></div>
      <nav aria-label="Main navigation">{pages.map(({ name, icon: Icon }) => <button key={name} className={page === name ? 'nav-item selected' : 'nav-item'} onClick={() => { setPage(name); setError(''); }}><Icon size={19} />{name}{name === 'Training' && jobs.filter(active).length > 0 && <span className="nav-count">{jobs.filter(active).length}</span>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="local-note"><LockKeyhole size={16} /><div><strong>Your machine. Your data.</strong><p>Private training workspace</p></div></div><button className="nav-item" onClick={() => void run(async () => { await api('/logout', json('POST')); setSession(null); setProjectId(''); setProjects([]); })}><LogOut size={17} /> Sign out</button></div>
    </aside>
    <div className="main-shell"><header className="topbar"><div className="breadcrumb">Workspace <ChevronRight size={14} /><strong>{project?.name || 'Getting started'}</strong></div><div className="topbar-right"><span className={`worker-status ${session.worker_online ? 'online' : ''}`}><span />{session.worker_online ? 'Worker online' : 'Worker offline'}</span><span className="avatar" title="Workspace administrator">AD</span></div></header>
      <main className="main-content"><div className="page-heading"><div><span className="eyebrow">LOCAL MODEL STUDIO</span><h1>{page === 'Overview' ? 'Your intelligence, built here.' : page === 'Dataset' ? 'Start with your knowledge.' : page === 'Training' ? 'Bring your model to life.' : page === 'Models' ? 'Your model library.' : page === 'Playground' ? 'Put your model to work.' : 'Workspace settings.'}</h1><p>{page === 'Overview' ? 'From your documents to a model you own. All in one workspace.' : page === 'Dataset' ? 'Import, review, and refine the text your model will learn from.' : page === 'Training' ? 'Configure a training run and watch your model learn.' : page === 'Models' ? 'Download your trained models and run them anywhere, offline.' : page === 'Playground' ? 'Try prompts against a trained model using only local files.' : 'Connection details and operating limits for this installation.'}</p></div>
        {page === 'Overview' && <button className="primary" onClick={() => projectId ? setPage('Training') : setCreating(true)}><Plus size={17} />New training run</button>}
      </div>
      {error && <div className="alert error" role="alert"><span>{error}</span><button className="icon-button" onClick={() => setError('')} aria-label="Dismiss error"><X size={18} /></button></div>}
      {notice && <div className="alert success" role="status"><Check size={18} /><span>{notice}</span></div>}
      {!session.worker_online && <div className="alert warning"><Radio size={18} /><span>The compute worker is offline. You can prepare data; queued jobs will start when it reconnects.</span></div>}

      {!projectId && page !== 'Settings' ? <section className="panel welcome-panel"><Empty title="Make room for your first model" text="Create a project to keep your documents, training runs, and models together." action={<button className="primary" onClick={() => setCreating(true)}><FolderPlus size={18} />Create your first project</button>} /></section> : <>
      {page === 'Overview' && <>
        <div className="stats-grid">{[
          { label: 'Source documents', value: documents.length, icon: FileText, hint: `${readyDocuments.length} ready for training` },
          { label: 'Dataset characters', value: documents.reduce((sum, d) => sum + d.characters, 0), icon: Database, hint: 'Reviewed text across your files' },
          { label: 'Training runs', value: trainJobs.length, icon: Activity, hint: `${trainJobs.filter(active).length} queued or running` },
          { label: 'Exported models', value: models.length, icon: Box, hint: 'Ready for offline inference' },
        ].map(stat => <section className="stat-card" key={stat.label}><div><span>{stat.label}</span><stat.icon size={19} /></div><strong>{number(stat.value)}</strong><small>{stat.hint}</small></section>)}</div>
        <section className="journey"><div><span className="eyebrow">FROM KNOWLEDGE TO INTELLIGENCE</span><h2>A simple path to your own model.</h2><p>Bring your files. Train a small model.<br />Keep the result, wherever you work.</p><button className="text-button" onClick={() => setPage('Dataset')}>Build your dataset <ArrowRight size={16} /></button></div><div className="journey-steps">{[{ n: '01', icon: UploadCloud, title: 'Prepare', text: 'PDFs, docs & images', done: !!readyDocuments.length }, { n: '02', icon: Cpu, title: 'Fine-tune', text: 'Learn from your text', done: !!models.length }, { n: '03', icon: ArrowDownToLine, title: 'Make it yours', text: 'Export & run offline', done: !!models.length }].map(step => <div key={step.n} className="journey-step"><span className="step-number">{step.n}</span><div className={`step-icon ${step.done ? 'complete' : ''}`}><step.icon size={24} /></div><strong>{step.title}</strong><small>{step.text}</small></div>)}</div></section>
        <div className="two-column"><section className="panel"><div className="panel-heading"><h2>Recent activity</h2><button className="text-button" onClick={() => setPage('Training')}>View all <ArrowRight size={15} /></button></div>{jobRows(jobs.slice(0, 5))}</section><section className="panel compact-panel"><div className="panel-heading"><h2>Built to stay local</h2><LockKeyhole size={18} /></div><div className="feature"><Database /><div><h3>Data stays with you</h3><p>Documents are processed on this server. They are not sent to a training service.</p></div></div><div className="feature"><Box /><div><h3>A portable model</h3><p>Export merged weights and tokenizer in a single downloadable package.</p></div></div><div className="feature"><Terminal /><div><h3>Works without the cloud</h3><p>Once dependencies and model files are installed, inference runs offline.</p></div></div></section></div>
      </>}

      {page === 'Dataset' && <>
        <div className={`upload-zone ${dragging ? 'dragging' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={e => { e.preventDefault(); setDragging(false); void upload(Array.from(e.dataTransfer.files)); }}>
          <div className="upload-symbol"><UploadCloud size={27} /></div><h2>Give your model something to learn.</h2><p>Drop files here, or choose them from your computer.</p><button className="primary" disabled={busy} onClick={() => fileInput.current?.click()}>{busy ? <LoaderCircle className="spin" size={17} /> : <Plus size={17} />}Choose files</button><small>PDF · DOCX · TXT · Markdown · CSV · Images &nbsp; / &nbsp; Up to 20 MB each</small>
          <input ref={fileInput} hidden type="file" multiple accept=".txt,.md,.csv,.pdf,.docx,.png,.jpg,.jpeg,.webp,.tiff" aria-label="Upload documents" onChange={e => { void upload(Array.from(e.target.files || [])); e.target.value = ''; }} />
        </div>
        <p className="hint dataset-hint">Images contribute OCR text, not visual understanding. Scanned PDFs need OCR before upload. Review extracted text before training.</p>
        <section className="panel"><div className="panel-heading"><h2>Source documents <span className="count">{documents.length}</span></h2><input className="search" type="search" placeholder="Find a document…" aria-label="Find a document" value={search} onChange={e => setSearch(e.target.value)} /></div>
          {documents.length ? <div className="table-wrap"><table><thead><tr><th>Document</th><th>Status</th><th>Characters</th><th>Actions</th></tr></thead><tbody>{documents.filter(d => d.name.toLowerCase().includes(search.toLowerCase())).map(doc => <tr key={doc.id}><td><div className="file-name"><FileText size={19} /><div><strong>{doc.name}</strong>{doc.error && <small className="error-text">{doc.error}</small>}</div></div></td><td><Badge state={doc.state} /></td><td className="mono">{number(doc.characters)}</td><td><div className="row-actions"><button className="secondary small" disabled={busy || doc.state === 'processing'} onClick={() => void run(async () => setEditing(await api<Document>(`/documents/${doc.id}`)))}>Review text</button><button className="icon-button" aria-label={`Delete ${doc.name}`} disabled={busy || doc.state === 'processing'} onClick={() => setDeleting(doc)}><Trash2 size={16} /></button></div></td></tr>)}</tbody></table>{search && !documents.some(d => d.name.toLowerCase().includes(search.toLowerCase())) && <p className="no-results">No documents match your search.</p>}</div> : <Empty title="A fresh canvas" text="Upload your first document to begin building a dataset." />}
        </section>
      </>}

      {page === 'Training' && <>
        <div className="training-layout"><section className="panel"><div className="panel-heading"><h2>Configure a run</h2><span className="label-tag">LoRA fine-tuning</span></div><form className="form-content" onSubmit={e => { e.preventDefault(); void run(async () => { await api(`/projects/${projectId}/train`, json('POST', trainConfig)); await refresh(); setNotice('Training queued. You can leave this page while it runs.'); }); }}>
          <label>Base model<select value={trainConfig.base_model} onChange={e => setTrainConfig({ ...trainConfig, base_model: e.target.value })}>{session.models.map(model => <option key={model}>{model}</option>)}</select><small>Start small. Larger models need more memory and compute.</small></label>
          <div className="form-row"><label>Epochs<input type="number" min="1" max="10" required value={trainConfig.epochs} onChange={e => setTrainConfig({ ...trainConfig, epochs: Number(e.target.value) })} /></label><label>Sequence length<select value={trainConfig.block_size} onChange={e => setTrainConfig({ ...trainConfig, block_size: Number(e.target.value) })}>{[64, 128, 256, 512].map(n => <option key={n}>{n}</option>)}</select></label></div>
          <label>Learning rate<input type="number" min="0.000001" max="0.01" step="0.000001" required value={trainConfig.learning_rate} onChange={e => setTrainConfig({ ...trainConfig, learning_rate: Number(e.target.value) })} /></label>
          <label className="checkbox-label"><input type="checkbox" checked={trainConfig.offline} onChange={e => setTrainConfig({ ...trainConfig, offline: e.target.checked })} /><span>Use cached model files only<small>No model downloads for this run.</small></span></label>
          <div className="dataset-summary"><Database size={19} /><div><strong>{readyDocuments.length} ready documents</strong><small>Text is snapshotted when you start the run.</small></div><button type="button" className="text-button" onClick={() => setPage('Dataset')}>Review</button></div>
          <button className="primary wide" disabled={busy || !readyDocuments.length || !trainConfig.base_model}>{busy ? <LoaderCircle className="spin" size={17} /> : <Play size={16} />}Start training</button><p className="hint">The first run may download the base model. Fine-tuning learns text patterns; it does not guarantee factual recall.</p>
        </form></section>
        <section className="panel training-chart"><div className="panel-heading"><h2>Latest training loss</h2>{trainJobs[0] && <Badge state={trainJobs[0].status} />}</div><div className="chart-content"><div className="loss-value">{metrics.length ? metrics.at(-1)!.loss.toFixed(4) : '—'}<small>latest loss</small></div><LossChart metrics={metrics} />{trainJobs[0] && <div className="run-detail"><code>RUN #{short(trainJobs[0].id)}</code><p>{trainJobs[0].message || 'Waiting for worker'}</p><progress max="1" value={trainJobs[0].progress} aria-label="Latest training progress" /></div>}</div></section></div>
        <section className="panel"><div className="panel-heading"><h2>Job history</h2><span className="hint">Last 100 jobs · updates automatically</span></div>{jobRows(jobs)}</section>
      </>}

      {page === 'Models' && <>
        {models.length ? <div className="model-grid">{models.map(model => <article className="panel model-card" key={model.id}><div className="model-top"><span className="model-icon"><Box size={26} /></span><Badge state="ready" /></div><h2>{project?.name} <span>#{short(model.id)}</span></h2><p>{model.result?.base_model}</p><div className="model-facts"><span>FORMAT<strong>Safetensors + tokenizer</strong></span><span>TRAINING STEPS<strong>{model.result?.steps ?? '—'}</strong></span><span>CREATED<strong>{date(model.created)}</strong></span><span>FINAL LOSS<strong>{model.result?.final_loss?.toFixed(4) ?? '—'}</strong></span></div><div className="model-actions"><a className="primary" href={`/api/models/${model.id}/download`}><ArrowDownToLine size={16} />Download ZIP</a><button className="secondary" onClick={() => { setSelectedModel(model.id); setPage('Playground'); }}><FlaskConical size={16} />Try model</button></div></article>)}</div> : <section className="panel"><Empty title="Your next model belongs here" text="Complete a training run to export and test your first model." action={<button className="primary" onClick={() => setPage('Training')}><Play size={16} />Configure training</button>} /></section>}
        <section className="offline-guide"><Terminal size={24} /><div><h3>Take your model offline</h3><p>Extract the ZIP, install this app’s Python dependencies, and run the included CLI with your model folder. The export contains merged weights; no base-model download is needed.</p><code>python offline.py ./my-model --prompt "Explain this topic"</code><small>The package uses Transformers. GGUF and Ollama conversion are not included.</small></div></section>
      </>}

      {page === 'Playground' && <section className="panel playground"><div className="panel-heading"><h2><Sparkles size={18} />Local inference</h2><span className="label-tag"><LockKeyhole size={12} /> Local files only</span></div>{models.length ? <div className="playground-content"><div className="playground-config"><label>Trained model<select value={selectedModel || models[0]?.id} onChange={e => setSelectedModel(e.target.value)}>{models.map(model => <option value={model.id} key={model.id}>{project?.name} · #{short(model.id)}</option>)}</select></label><label>Maximum new tokens<input type="number" min="1" max="512" required value={maxTokens} onChange={e => setMaxTokens(Number(e.target.value))} /></label></div><form onSubmit={e => { e.preventDefault(); void run(async () => { const result = await api<{ id: string }>(`/models/${selectedModel || models[0].id}/generate`, json('POST', { prompt, max_new_tokens: maxTokens })); setGenerationId(result.id); await refresh(); }); }}><label>Your prompt<textarea rows={5} required maxLength={16000} placeholder="Give your model a starting point…" value={prompt} onChange={e => setPrompt(e.target.value)} /></label><div className="prompt-footer"><small>Text completion · no external inference service</small><button className="primary" disabled={busy || !prompt.trim() || (!!generation && active(generation)) || maxTokens < 1 || maxTokens > 512}><Play size={16} />Generate</button></div></form><div className="response-area" aria-live="polite"><div className="response-heading"><strong><Sparkles size={17} />Model output</strong>{generation && <Badge state={generation.status} />}</div>{generation ? generation.result?.text !== undefined ? <pre>{generation.result.text || '(The model returned no additional text.)'}</pre> : generation.error ? <p className="error-text">{generation.error}</p> : <p className="muted">{active(generation) ? 'Your generation job is queued or running. Compute is shared with training.' : 'Generation cancelled.'}</p> : <p className="muted">Your model’s response will appear here.</p>}</div></div> : <Empty title="A place to experiment" text="Train a model first, then test it with your own prompts here." action={<button className="primary" onClick={() => setPage('Training')}>Go to training <ArrowRight size={16} /></button>} />}</section>}

      {page === 'Settings' && <div className="settings-grid"><section className="panel"><div className="panel-heading"><h2>Installation</h2><Settings2 size={19} /></div><dl className="settings-list"><div><dt>Access</dt><dd>Single administrator</dd></div><div><dt>Compute worker</dt><dd><Badge state={session.worker_online ? 'ready' : 'offline'} /></dd></div><div><dt>Training method</dt><dd>LoRA with merged export</dd></div><div><dt>Compute selection</dt><dd>CUDA when available, otherwise CPU</dd></div><div><dt>Max upload</dt><dd>20 MB per file</dd></div><div><dt>Max training dataset</dt><dd>2 million characters</dd></div><div><dt>Concurrent compute jobs</dt><dd>1</dd></div></dl></section><section className="panel"><div className="panel-heading"><h2>Available base models</h2><Cpu size={19} /></div><div className="form-content">{session.models.map(model => <div className="configured-model" key={model}><Box size={18} /><span>{model}</span></div>)}<p className="hint">The administrator configures model access in the server environment. The base model’s license applies to trained exports.</p><div className="info-box"><h3>Before you share a model</h3><p>Review your dataset, evaluate on unseen prompts, and verify that the export runs on your intended offline machine. Models may memorize training text.</p></div></div></section></div>}
      </>}
      {page === 'Settings' && <div className="settings-actions"><button className="secondary" onClick={() => setCreating(true)}><Plus size={16} />New project</button><button className="secondary" onClick={() => void run(async () => { await api('/logout', json('POST')); setSession(null); setProjectId(''); setProjects([]); })}><LogOut size={16} />Sign out</button></div>}
      <footer className="footer"><span>Local Model Studio</span><span>Built for your knowledge. Powered by your compute.</span></footer>
      </main></div>
    {creating && <Modal title="Create a project" close={() => !busy && setCreating(false)}><form onSubmit={e => { e.preventDefault(); void run(async () => { const result = await api<{ id: string }>('/projects', json('POST', { name: projectName })); setProjects(await api<Project[]>('/projects')); setProjectId(result.id); setProjectName(''); setCreating(false); setNotice('Project created. Add your first documents.'); setPage('Dataset'); }); }}><p>Keep a dataset, its training runs, and exported models in one place.</p><label>Project name<input autoFocus required maxLength={80} value={projectName} onChange={e => setProjectName(e.target.value)} placeholder="e.g. Product knowledge" /></label>{error && <p role="alert" className="error-text">{error}</p>}<div className="modal-actions"><button type="button" className="secondary" disabled={busy} onClick={() => setCreating(false)}>Cancel</button><button className="primary" disabled={busy || !projectName.trim()}>Create project <ArrowRight size={16} /></button></div></form></Modal>}
    {editing && <Modal title={`Review ${editing.name}`} close={() => !busy && setEditing(null)}><form onSubmit={e => { e.preventDefault(); void run(async () => { await api(`/documents/${editing.id}`, json('PUT', { text: editing.text || '', revision: editing.revision })); setEditing(null); await refresh(); setNotice('Document text saved. Existing training snapshots are unchanged.'); }); }}><p>Correct extraction errors and remove text you do not want to train on.</p><label>Extracted text<textarea className="editor" autoFocus rows={15} maxLength={2000000} value={editing.text || ''} onChange={e => setEditing({ ...editing, text: e.target.value })} /></label>{error && <p role="alert" className="error-text">{error}</p>}<div className="modal-actions"><span className="hint">{number((editing.text || '').length)} characters</span><button type="button" className="secondary" disabled={busy} onClick={() => setEditing(null)}>Discard edits</button><button className="primary" disabled={busy}>Save text</button></div></form></Modal>}
    {deleting && <Modal title="Delete document?" close={() => !busy && setDeleting(null)}><p>Remove <strong>{deleting.name}</strong> and its extracted text from this project? Existing training snapshots and models will remain.</p>{error && <p role="alert" className="error-text">{error}</p>}<div className="modal-actions"><button className="secondary" disabled={busy} onClick={() => setDeleting(null)}>Keep document</button><button className="danger" disabled={busy} onClick={() => void run(async () => { await api(`/documents/${deleting.id}`, json('DELETE')); setDeleting(null); await refresh(); setNotice('Document deleted.'); })}>Delete document</button></div></Modal>}
  </div>;
}

class ErrorBoundary extends React.Component<{ children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <main className="loading-page"><h1>Something went wrong.</h1><p>Your saved projects and jobs are still on the server.</p><button className="primary" onClick={() => location.reload()}>Reload workspace</button></main> : this.props.children; }
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><ErrorBoundary><App /></ErrorBoundary></React.StrictMode>);
