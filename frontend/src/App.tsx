import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Cpu,
  Info,
  Moon,
  Pause,
  Play,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  StepForward,
  Sun,
  Zap,
} from 'lucide-react';
import { CodePane } from './components/CodePane';
import { DemoShowcase } from './components/DemoShowcase';
import { DetailTabs } from './components/DetailTabs';
import { MemoryCards } from './components/MemoryCards';
import { PredictModal } from './components/PredictModal';
import { StructureView } from './components/StructureView';
import type { CacheConfig, DemoItem, RunResponse } from './types';
import './App.css';

const DEFAULT_CONFIG: CacheConfig = {
  l1_size: 32768,
  l2_size: 262144,
  line_size: 64,
  associativity: 8,
};

const COMPARE_ID = '__compare_array_vs_list__';
const CUSTOM_ID = '__custom_code__';

export function App() {
  const [demos, setDemos] = useState<DemoItem[]>([]);
  const [modeId, setModeId] = useState<string>('array_traversal');
  const [implMode, setImplMode] = useState<'heap' | 'stack'>('heap');
  const [codeTab, setCodeTab] = useState<'array' | 'list'>('array');
  const [code, setCode] = useState<string>('');

  const [cacheConfig] = useState<CacheConfig>(DEFAULT_CONFIG);
  const [showCacheOverlay, setShowCacheOverlay] = useState(false);
  const [showInspector, setShowInspector] = useState(false);
  const [showDemoPage, setShowDemoPage] = useState(false);
  const [codeEditing, setCodeEditing] = useState(false);
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    return window.localStorage.getItem('corelens_theme') === 'dark' ? 'dark' : 'light';
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    window.localStorage.setItem('corelens_theme', theme);
  }, [theme]);

  const [runData, setRunData] = useState<RunResponse | null>(null);
  const [compareListData, setCompareListData] = useState<RunResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);

  const [predictOpen, setPredictOpen] = useState(false);
  const [predictChoice, setPredictChoice] = useState<number | null>(null);

  const arrayDemo = useMemo(() => demos.find((d) => d.id === 'array_traversal') ?? null, [demos]);
  const listDemo = useMemo(() => demos.find((d) => d.id === 'linked_list_traversal') ?? null, [demos]);
  const activeDemo = useMemo(
    () => (modeId === COMPARE_ID ? arrayDemo : demos.find((d) => d.id === modeId) ?? null),
    [demos, modeId, arrayDemo]
  );

  const runProgram = useCallback(
    async (sourceToRun: string, cfg: CacheConfig, isCompare: boolean, listSource?: string) => {
      setRunning(true);
      setIsPlaying(false);
      try {
        if (isCompare && listSource) {
          const [rArr, rList] = await Promise.all([
            fetch('/api/run', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ code: sourceToRun, cache_config: cfg, max_events: 1500 }),
            }).then((r) => r.json()),
            fetch('/api/run', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ code: listSource, cache_config: cfg, max_events: 1500 }),
            }).then((r) => r.json()),
          ]);
          setRunData(rArr);
          setCompareListData(rList);
          setCurrentIndex(0);
          if (rArr.ok && rArr.timeline?.length > 0) setIsPlaying(true);
        } else {
          const res = await fetch('/api/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code: sourceToRun, cache_config: cfg, max_events: 1500 }),
          });
          const data: RunResponse = await res.json();
          setRunData(data);
          setCompareListData(null);
          setCurrentIndex(0);
          if (data.ok && data.timeline && data.timeline.length > 0) setIsPlaying(true);
        }
      } catch (err) {
        setRunData({ ok: false, error: String(err) });
      } finally {
        setRunning(false);
      }
    },
    []
  );

  useEffect(() => {
    fetch('/api/demos')
      .then((r) => r.json())
      .then((d: { demos: DemoItem[] }) => {
        setDemos(d.demos);
        const arr = d.demos.find((x) => x.id === 'array_traversal') ?? d.demos[0];
        if (arr) {
          setModeId(arr.id);
          setCode(arr.code);
        }
      })
      .catch(() => {});
  }, []);

  const isCompare = modeId === COMPARE_ID && Boolean(compareListData);
  const timelineA = useMemo(() => runData?.timeline ?? [], [runData]);
  const timelineB = useMemo(() => compareListData?.timeline ?? [], [compareListData]);
  const gdbSteps = useMemo(() => runData?.gdb_steps ?? [], [runData]);
  const detectedView = useMemo<
    'memory' | 'call_frames' | 'matrix_2d' | 'bst_tree' | 'hash_table' | 'linked_list'
  >(() => {
    if (isCompare) return 'memory';
    if (activeDemo?.view && activeDemo.view !== 'memory' && gdbSteps.length > 0) {
      return activeDemo.view;
    }
    // Keep Heap linked_list_traversal / pool_list in memory-box mode so cache bands & arrows show
    const usesMalloc = code.includes('malloc(') || code.includes('calloc(');
    if (activeDemo?.view === 'memory' && usesMalloc) {
      return 'memory';
    }
    // Auto-detect representation for Stack mode or Custom Code from GDB trace
    if (gdbSteps.some((s) => s.bst && s.bst.nodes && s.bst.nodes.length > 0)) return 'bst_tree';
    if (gdbSteps.some((s) => s.hash_table && s.hash_table.buckets.length > 0)) return 'hash_table';
    if (gdbSteps.some((s) => s.linked_list && s.linked_list.nodes.length > 0)) return 'linked_list';
    if (gdbSteps.some((s) => s.matrix_2d)) return 'matrix_2d';
    const hasHeap = timelineA.some((e) => e.region === 'heap');
    if (!hasHeap && gdbSteps.some((s) => s.frames && s.frames.length > 1)) return 'call_frames';
    return 'memory';
  }, [isCompare, activeDemo, gdbSteps, timelineA, code]);
  const activeView = detectedView;
  const maxSteps =
    activeView !== 'memory'
      ? gdbSteps.length
      : Math.max(timelineA.length, timelineB.length);

  useEffect(() => {
    if (!isPlaying || maxSteps === 0) return;
    const timer = window.setInterval(() => {
      setCurrentIndex((prev) => {
        if (prev >= maxSteps - 1) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 180);
    return () => window.clearInterval(timer);
  }, [isPlaying, maxSteps]);

  const getDemoCode = useCallback((d: DemoItem, impl: 'heap' | 'stack') => {
    return impl === 'stack' && d.stack_code ? d.stack_code : d.code;
  }, []);

  const handleSelectMode = (id: string, overrideImpl?: 'heap' | 'stack', autoRun = false) => {
    const nextImpl = overrideImpl ?? implMode;
    if (overrideImpl) setImplMode(overrideImpl);
    setModeId(id);
    setIsPlaying(false);
    setCurrentIndex(0);
    setPredictChoice(null);
    setRunData(null);
    setCompareListData(null);
    if (id === CUSTOM_ID) {
      setCode('');
      setCodeEditing(true);
      return;
    }
    setCodeEditing(false);
    if (id === COMPARE_ID && arrayDemo && listDemo) {
      const arrSrc = getDemoCode(arrayDemo, nextImpl);
      const lstSrc = getDemoCode(listDemo, nextImpl);
      setCode(codeTab === 'array' ? arrSrc : lstSrc);
      if (autoRun) runProgram(arrSrc, cacheConfig, true, lstSrc);
      return;
    }
    const found = demos.find((d) => d.id === id);
    if (!found) return;
    const src = getDemoCode(found, nextImpl);
    setCode(src);
    if (autoRun) runProgram(src, cacheConfig, false);
  };

  const handleSwitchImpl = (nextImpl: 'heap' | 'stack') => {
    if (nextImpl === implMode) return;
    setImplMode(nextImpl);
    if (modeId === CUSTOM_ID) return;
    handleSelectMode(modeId, nextImpl, false);
  };

  const shownTimelineForCode = isCompare && codeTab === 'list' ? timelineB : timelineA;
  const shownCode =
    isCompare && arrayDemo && listDemo
      ? codeTab === 'list'
        ? getDemoCode(listDemo, implMode)
        : getDemoCode(arrayDemo, implMode)
      : code;
  const currentGdbStep =
    activeView !== 'memory' && gdbSteps.length > 0
      ? gdbSteps[Math.min(currentIndex, gdbSteps.length - 1)]
      : null;
  const currentEvent = shownTimelineForCode[Math.min(currentIndex, shownTimelineForCode.length - 1)] ?? null;
  const activeLine = currentGdbStep ? currentGdbStep.line : currentEvent?.line;
  const activeLocals = useMemo(() => {
    if (!currentGdbStep) return currentEvent?.locals;
    const out: Record<string, string> = {};
    for (const [k, info] of Object.entries(currentGdbStep.locals ?? {})) {
      if (info.kind === 'array') {
        out[k] = `[${(info.values ?? []).slice(0, 12).join(', ')}]`;
      } else {
        out[k] = String(info.value ?? '?');
      }
    }
    return out;
  }, [currentGdbStep, currentEvent]);

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="brand-group">
          <div className="brand-mark">
            <Cpu size={18} />
          </div>
          <span className="brand-logo">CoreLens</span>

          <select
            className="select-input"
            value={modeId === CUSTOM_ID ? '' : modeId}
            onChange={(e) => handleSelectMode(e.target.value)}
            aria-label="Select demo program"
          >
            {modeId === CUSTOM_ID && (
              <option value="" disabled>
                Select demo...
              </option>
            )}
            {demos.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title}
              </option>
            ))}
            <option value={COMPARE_ID}>Array vs. Linked List (Side-by-Side)</option>
          </select>

          <button
            className="toolbar-btn run-btn"
            onClick={() => {
              setCodeEditing(false);
              if (modeId === COMPARE_ID && arrayDemo && listDemo) {
                const arrSrc = getDemoCode(arrayDemo, implMode);
                const lstSrc = getDemoCode(listDemo, implMode);
                runProgram(arrSrc, cacheConfig, true, lstSrc);
              } else {
                runProgram(code, cacheConfig, false);
              }
            }}
            disabled={running || (modeId === CUSTOM_ID && !code.trim())}
            title="Compile and run C code"
          >
            <Zap size={14} /> {running ? 'Running...' : 'Run'}
          </button>

          <div className="impl-segmented" role="group" aria-label="Memory implementation">
            <button
              className={`impl-btn ${implMode === 'heap' ? 'active heap' : ''}`}
              onClick={() => handleSwitchImpl('heap')}
              title="Heap (malloc) implementation"
            >
              Heap
            </button>
            <button
              className={`impl-btn ${implMode === 'stack' ? 'active stack' : ''}`}
              onClick={() => handleSwitchImpl('stack')}
              title="Stack (no malloc) implementation"
            >
              Stack
            </button>
          </div>

          <button
            className={`toolbar-btn ${modeId === CUSTOM_ID ? 'active' : 'subtle'}`}
            onClick={() => handleSelectMode(CUSTOM_ID)}
            title="Write your own custom C code"
          >
            Custom
          </button>

          <button
            className="toolbar-btn subtle"
            onClick={() => setShowDemoPage(true)}
            title="Open interactive CoreLens Demo Tour"
          >
            <Sparkles size={14} /> Demo
          </button>
        </div>

        <div className="transport-bar">
          <button
            className={`toolbar-btn ${showCacheOverlay ? 'active' : 'subtle'}`}
            onClick={() => setShowCacheOverlay((v) => !v)}
            title="Highlight cache hits and misses"
          >
            Cache view
          </button>

          <button
            className={`toolbar-btn ${showInspector ? 'active' : 'subtle'}`}
            onClick={() => setShowInspector((v) => !v)}
            title="Show syscalls, simulated vs real, and cache sets"
          >
            <SlidersHorizontal size={14} /> Details
          </button>

          <button
            className="toolbar-btn"
            onClick={() => {
              setIsPlaying(false);
              setCurrentIndex((i) => Math.min(Math.max(0, maxSteps - 1), i + 1));
            }}
            disabled={maxSteps === 0}
          >
            <StepForward size={14} /> Step
          </button>

          <button
            className="toolbar-btn"
            onClick={() => {
              if (maxSteps === 0) return;
              if (currentIndex >= maxSteps - 1) setCurrentIndex(0);
              setIsPlaying((p) => !p);
            }}
            disabled={maxSteps === 0}
          >
            {isPlaying ? <Pause size={14} /> : <Play size={14} />} {isPlaying ? 'Pause' : 'Play'}
          </button>

          <button
            className="icon-btn"
            onClick={() => {
              setIsPlaying(false);
              setCurrentIndex(0);
            }}
            title="Reset to start"
            disabled={maxSteps === 0}
          >
            <RotateCcw size={14} />
          </button>

          <button
            className="icon-btn"
            onClick={() => setTheme((t) => (t === 'light' ? 'dark' : 'light'))}
            title={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
            aria-label="Toggle theme"
          >
            {theme === 'light' ? <Moon size={14} /> : <Sun size={14} />}
          </button>

          <span className="step-counter">
            {maxSteps > 0 ? `${currentIndex + 1} / ${maxSteps}` : '0 / 0'}
          </span>
        </div>
      </header>

      {/* Contextual Heap vs Stack explainer when switching demos/modes */}
      <div className={`context-explainer ${implMode}`}>
        <Info size={14} className="context-icon" />
        <span className="context-mode-badge">
          {modeId === CUSTOM_ID ? 'Custom C' : implMode === 'heap' ? 'Heap (malloc)' : 'Stack (no malloc)'}
        </span>
        <span className="context-text">
          {modeId === CUSTOM_ID
            ? 'Write or paste any C code, then click Run — CoreLens automatically detects Stack variables, Heap allocations, Call Frames, 2D Grids, Trees, or Hash Tables.'
            : implMode === 'heap'
              ? `Heap mode allocates data dynamically with malloc() (0x5... addresses) while a pointer on the Stack (0x7f...) points to it. ${activeDemo?.description ?? ''} Click Run to trace.`
              : `Stack mode keeps everything as local variables inside main()'s Stack frame (0x7f... addresses) with zero malloc() — automatic lifetime, simpler for beginners. ${activeDemo?.description ?? ''} Click Run to trace.`}
        </span>
      </div>

      <main className="workspace-grid">
        <section className="left-col">
          {isCompare && (
            <div className="code-compare-tabs">
              <button
                className={`code-tab-btn ${codeTab === 'array' ? 'active' : ''}`}
                onClick={() => setCodeTab('array')}
              >
                array_traversal.c
              </button>
              <button
                className={`code-tab-btn ${codeTab === 'list' ? 'active' : ''}`}
                onClick={() => setCodeTab('list')}
              >
                linked_list_traversal.c
              </button>
            </div>
          )}
          <CodePane
            code={shownCode}
            onChange={(next) => {
              if (modeId === COMPARE_ID) {
                setModeId(codeTab === 'list' ? 'linked_list_traversal' : 'array_traversal');
              }
              setCode(next);
            }}
            activeLine={activeLine}
            locals={activeLocals}
            isPlaying={isPlaying}
            editing={codeEditing}
            onToggleEditing={setCodeEditing}
          />
        </section>

        <section className="right-col">
          {isCompare ? (
            <div className="compare-stack">
              <MemoryCards
                title="1. Array (contiguous)"
                timeline={timelineA}
                currentIndex={currentIndex}
                lineSize={cacheConfig.line_size}
                showCacheInfo={true}
              />
              <MemoryCards
                title="2. Linked List (scattered)"
                timeline={timelineB}
                currentIndex={currentIndex}
                lineSize={cacheConfig.line_size}
                showCacheInfo={true}
              />
            </div>
          ) : activeView !== 'memory' ? (
            <StructureView viewType={activeView} step={currentGdbStep} />
          ) : (
            <MemoryCards
              timeline={timelineA}
              currentIndex={currentIndex}
              lineSize={cacheConfig.line_size}
              showCacheInfo={showCacheOverlay}
            />
          )}

          {showInspector && (
            <DetailTabs
              timeline={shownTimelineForCode}
              currentIndex={currentIndex}
              stats={isCompare && codeTab === 'list' ? compareListData?.stats : runData?.stats}
              realTimeMs={
                isCompare && codeTab === 'list' ? compareListData?.real_time_ms : runData?.real_time_ms
              }
              perf={runData?.perf}
              showRealNames={true}
            />
          )}
        </section>
      </main>

      <footer className="output-panel">
        <span className="output-label">Output:</span>
        <pre className="output-text">
          {runData?.ok === false
            ? runData.error || runData.compiler_stderr
            : isCompare && compareListData
              ? [runData?.stdout?.trim(), compareListData?.stdout?.trim()].filter(Boolean).join('\n')
              : [runData?.stdout, runData?.stderr].filter(Boolean).join('\n').trim() || '—'}
        </pre>
        {runData?.real_time_ms !== undefined && (
          <span className="timing-chip">{runData.real_time_ms} ms</span>
        )}
      </footer>

      <PredictModal
        open={predictOpen}
        demoTitle={activeDemo?.title ?? 'Demo'}
        quiz={activeDemo?.quiz ?? null}
        selectedOption={predictChoice}
        onSelectOption={setPredictChoice}
        onRunNow={() => {
          setPredictOpen(false);
          if (modeId === COMPARE_ID && arrayDemo && listDemo) {
            runProgram(arrayDemo.code, cacheConfig, true, listDemo.code);
          } else {
            runProgram(code, cacheConfig, false);
          }
        }}
        onSkip={() => setPredictOpen(false)}
      />

      {showDemoPage && (
        <DemoShowcase
          onClose={() => setShowDemoPage(false)}
          onTryDemo={(demoId, impl) => {
            setShowDemoPage(false);
            handleSelectMode(demoId, impl, true);
          }}
        />
      )}
    </div>
  );
}

export default App;
