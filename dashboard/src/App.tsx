import { useEffect, useState } from 'react';

type Tab = 'overview' | 'explorer' | 'search' | 'graph' | 'prepare' | 'metrics' | 'config';

interface RepoStatus {
  repo_root: string;
  indexed_files: number;
  total_symbols: number;
  total_imports: number;
  total_calls: number;
  graph_nodes: number;
  graph_edges: number;
  languages: Record<string, number>;
  total_tokens: number;
  last_indexed_at: string | null;
}

interface FileRecord {
  path: string;
  language: string;
  line_count: number;
  token_estimate: number;
}

interface SymbolRecord {
  id: string;
  file_path: string;
  name: string;
  kind: string;
  signature: string;
  start_line: number;
}

interface GraphPayload {
  nodes: Array<{ id: string; label: string; type: string }>;
  edges: Array<{ source: string; target: string; relation: string }>;
  metadata: { total_nodes?: number; total_edges?: number };
}

export default function App() {
  const [tab, setTab] = useState<Tab>('overview');
  const [status, setStatus] = useState<RepoStatus | null>(null);
  const [files, setFiles] = useState<FileRecord[]>([]);
  const [symbols, setSymbols] = useState<SymbolRecord[]>([]);
  const [graph, setGraph] = useState<GraphPayload | null>(null);
  const [searchQ, setSearchQ] = useState('');
  const [task, setTask] = useState('Explain authentication flow');
  const [budget, setBudget] = useState(12000);
  const [format, setFormat] = useState<'markdown' | 'json' | 'text'>('markdown');
  const [rendered, setRendered] = useState('');
  const [evalRes, setEvalRes] = useState<Record<string, unknown> | null>(null);
  const [apiBase, setApiBase] = useState('');
  const [busy, setBusy] = useState(false);

  const loadOverview = async () => {
    try {
      const [s, f] = await Promise.all([
        fetch(`${apiBase}/api/status`).then((r) => r.json()),
        fetch(`${apiBase}/api/files`).then((r) => r.json()),
      ]);
      setStatus(s);
      setFiles(Array.isArray(f) ? f : []);
    } catch {
      // Backend may not be running yet
    }
  };

  useEffect(() => {
    void loadOverview();
  }, [apiBase]);

  const runReindex = async () => {
    setBusy(true);
    try {
      await fetch(`${apiBase}/api/index`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ incremental: true }),
      });
      await loadOverview();
    } finally {
      setBusy(false);
    }
  };

  const runSymbolSearch = async () => {
    const data = await fetch(`${apiBase}/api/symbols?q=${encodeURIComponent(searchQ)}`).then((r) => r.json());
    setSymbols(Array.isArray(data) ? data : []);
  };

  const loadGraph = async () => {
    const data = await fetch(`${apiBase}/api/graph?max_nodes=80`).then((r) => r.json());
    setGraph(data);
  };

  const runPrepare = async () => {
    setBusy(true);
    try {
      const res = await fetch(`${apiBase}/api/prepare`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task, token_budget: budget, format }),
      }).then((r) => r.json());
      setRendered(res.rendered ?? '');
    } finally {
      setBusy(false);
    }
  };

  const runEval = async () => {
    const res = await fetch(`${apiBase}/api/evaluate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: task, token_budget: budget }),
    }).then((r) => r.json());
    setEvalRes(res);
  };

  const tabs: Array<{ id: Tab; label: string }> = [
    { id: 'overview', label: 'Overview' },
    { id: 'explorer', label: 'Repository Explorer' },
    { id: 'search', label: 'Code Search' },
    { id: 'graph', label: 'Knowledge Graph' },
    { id: 'prepare', label: 'Context Prepare' },
    { id: 'metrics', label: 'Quality Metrics' },
    { id: 'config', label: 'Configuration' },
  ];

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">ContextForge</div>
        {tabs.map((t) => (
          <button
            key={t.id}
            className={`nav-btn ${tab === t.id ? 'active' : ''}`}
            onClick={() => {
              setTab(t.id);
              if (t.id === 'graph' && !graph) void loadGraph();
              if (t.id === 'search' && symbols.length === 0) void runSymbolSearch();
            }}
          >
            {t.label}
          </button>
        ))}
      </aside>

      <main className="main">
        {tab === 'overview' && (
          <section>
            <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
              <h2>Overview</h2>
              <button className="primary" onClick={runReindex} disabled={busy}>
                {busy ? 'Indexing…' : 'Incremental Re-index'}
              </button>
            </div>
            <div className="grid">
              <div className="card"><div className="card-label">Indexed Files</div><div className="card-val">{status?.indexed_files ?? 0}</div></div>
              <div className="card"><div className="card-label">Symbols</div><div className="card-val">{status?.total_symbols ?? 0}</div></div>
              <div className="card"><div className="card-label">Graph Nodes</div><div className="card-val">{status?.graph_nodes ?? 0}</div></div>
              <div className="card"><div className="card-label">Graph Edges</div><div className="card-val">{status?.graph_edges ?? 0}</div></div>
              <div className="card"><div className="card-label">Est. Tokens</div><div className="card-val">{(status?.total_tokens ?? 0).toLocaleString()}</div></div>
            </div>
            <div className="card">
              <div className="card-label">Languages</div>
              <p>{status ? Object.entries(status.languages).map(([k, v]) => `${k} (${v})`).join(' · ') || 'None' : 'Connect to backend API (default http://127.0.0.1:8000)'}</p>
            </div>
          </section>
        )}

        {tab === 'explorer' && (
          <section>
            <h2>Repository Explorer ({files.length} files)</h2>
            <table>
              <thead><tr><th>Path</th><th>Language</th><th>Lines</th><th>Est. Tokens</th></tr></thead>
              <tbody>
                {files.map((f) => (
                  <tr key={f.path}><td>{f.path}</td><td>{f.language}</td><td>{f.line_count}</td><td>{f.token_estimate}</td></tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {tab === 'search' && (
          <section>
            <h2>Code & Symbol Search</h2>
            <div className="row">
              <input value={searchQ} onChange={(e) => setSearchQ(e.target.value)} placeholder="Search symbol name…" style={{ minWidth: 260 }} />
              <button className="primary" onClick={runSymbolSearch}>Search</button>
            </div>
            <table>
              <thead><tr><th>Symbol</th><th>Kind</th><th>File</th><th>Line</th></tr></thead>
              <tbody>
                {symbols.map((s) => (
                  <tr key={s.id}><td>{s.name}</td><td>{s.kind}</td><td>{s.file_path}</td><td>{s.start_line}</td></tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {tab === 'graph' && (
          <section>
            <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
              <h2>Knowledge Graph</h2>
              <button className="primary" onClick={loadGraph}>Refresh</button>
            </div>
            <p>Nodes: {graph?.metadata.total_nodes ?? 0} | Edges: {graph?.metadata.total_edges ?? 0}</p>
            <pre>{graph ? graph.edges.slice(0, 60).map((e) => `${e.source} --[${e.relation}]--> ${e.target}`).join('\n') : 'Click Refresh to load graph edges.'}</pre>
          </section>
        )}

        {tab === 'prepare' && (
          <section>
            <h2>Context Preparation</h2>
            <div className="row">
              <input value={task} onChange={(e) => setTask(e.target.value)} style={{ flex: 1, minWidth: 240 }} />
              <input type="number" value={budget} onChange={(e) => setBudget(Number(e.target.value) || 12000)} style={{ width: 110 }} />
              <select value={format} onChange={(e) => setFormat(e.target.value as 'markdown' | 'json' | 'text')}>
                <option value="markdown">Markdown</option>
                <option value="json">JSON</option>
                <option value="text">Text</option>
              </select>
              <button className="primary" onClick={runPrepare} disabled={busy}>Generate</button>
              {rendered && (
                <button className="nav-btn active" onClick={() => void navigator.clipboard?.writeText(rendered)}>
                  Copy
                </button>
              )}
            </div>
            <pre>{rendered || 'Click Generate to build a token-optimized context package.'}</pre>
          </section>
        )}

        {tab === 'metrics' && (
          <section>
            <h2>Token Usage & Quality Metrics</h2>
            <div className="row">
              <input value={task} onChange={(e) => setTask(e.target.value)} style={{ flex: 1, minWidth: 240 }} />
              <button className="primary" onClick={runEval}>Evaluate Query</button>
            </div>
            <pre>{evalRes ? JSON.stringify(evalRes, null, 2) : 'Run an evaluation query to inspect utilization, relevance, redundancy, and latency.'}</pre>
          </section>
        )}

        {tab === 'config' && (
          <section>
            <h2>Configuration</h2>
            <div className="card">
              <div className="card-label">API Base URL (leave empty to use Vite dev proxy)</div>
              <div className="row" style={{ marginTop: 8 }}>
                <input value={apiBase} onChange={(e) => setApiBase(e.target.value)} placeholder="http://127.0.0.1:8000" style={{ minWidth: 280 }} />
                <button className="primary" onClick={loadOverview}>Reconnect</button>
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
