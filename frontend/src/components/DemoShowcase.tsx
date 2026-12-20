import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Cpu, Play, X } from 'lucide-react';
import './DemoShowcase.css';

interface DemoShowcaseProps {
  onClose: () => void;
  onTryDemo: (demoId: string, impl: 'heap' | 'stack') => void;
}

const SCENES = [
  { id: 'intro', label: 'Intro', start: 0, end: 0.18 },
  { id: 'stack-heap', label: 'Stack vs Heap', start: 0.18, end: 0.40 },
  { id: 'cache', label: 'Array vs List', start: 0.40, end: 0.64 },
  { id: 'structures', label: 'Structures', start: 0.64, end: 0.84 },
  { id: 'custom', label: 'Custom C', start: 0.84, end: 1.0 },
] as const;

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);

function windowOpacity(p: number, start: number, end: number, fade = 0.03) {
  if (p < start || p > end) return 0;
  if (start === 0) return p < end - fade ? 1 : clamp01((end - p) / fade);
  if (end >= 1) return p > start + fade ? 1 : clamp01((p - start) / fade);
  if (p < start + fade) return clamp01((p - start) / fade);
  if (p > end - fade) return clamp01((end - p) / fade);
  return 1;
}

export function DemoShowcase({ onClose, onTryDemo }: DemoShowcaseProps) {
  const scrollerRef = useRef<HTMLDivElement | null>(null);
  const [p, setP] = useState(0);

  useEffect(() => {
    const el = scrollerRef.current;
    if (!el) return;
    const onScroll = () => {
      const max = el.scrollHeight - el.clientHeight;
      setP(max > 0 ? clamp01(el.scrollTop / max) : 0);
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const jumpTo = (frac: number) => {
    const el = scrollerRef.current;
    if (!el) return;
    const max = el.scrollHeight - el.clientHeight;
    el.scrollTo({ top: max * frac, behavior: 'smooth' });
  };

  const activeScene = SCENES.find((s) => p >= s.start && p <= s.end) ?? SCENES[0];

  const oIntro = windowOpacity(p, 0, 0.18);
  const oStackHeap = windowOpacity(p, 0.18, 0.40);
  const oCache = windowOpacity(p, 0.40, 0.64);
  const oStructs = windowOpacity(p, 0.64, 0.84);
  const oCustom = windowOpacity(p, 0.84, 1.0);

  return (
    <div className="ds-root">
      {/* Top HUD (briefready style) */}
      <header className="ds-hud">
        <div className="ds-hud-brand">
          <div className="brand-mark">
            <Cpu size={16} />
          </div>
          <strong>CoreLens</strong>
          <span className="ds-badge">Linux Execution X-Ray</span>
        </div>

        <nav className="ds-hud-mid" aria-label="Demo sections">
          {SCENES.map((s) => (
            <button
              key={s.id}
              className={`ds-seg ${activeScene.id === s.id ? 'is-on' : ''}`}
              onClick={() => jumpTo(s.start + 0.04)}
            >
              {s.label}
            </button>
          ))}
        </nav>

        <div className="ds-hud-right">
          <button className="toolbar-btn active" onClick={() => onTryDemo('array_traversal', 'heap')}>
            <Play size={14} /> Open Workspace
          </button>
          <button className="icon-btn" onClick={onClose} title="Close Demo (Esc)">
            <X size={16} />
          </button>
        </div>
      </header>

      <div className="ds-progress" style={{ transform: `scaleX(${p})` }} />

      {/* Right-edge scene dots */}
      <div className="ds-dots">
        {SCENES.map((s) => (
          <button
            key={s.id}
            className={`ds-dot ${activeScene.id === s.id ? 'is-on' : ''}`}
            onClick={() => jumpTo(s.start + 0.04)}
            title={s.label}
          />
        ))}
      </div>

      {/* Scrollable track */}
      <div className="ds-scroller" ref={scrollerRef}>
        <div className="ds-track">
          <div className="ds-stage">
            <div className="ds-aura" />
            <div className="ds-aura-2" />

            {/* Scene 1: Intro */}
            <section className={`ds-scene ${oIntro > 0.2 ? 'is-live' : ''}`} style={{ opacity: oIntro }}>
              <div className="ds-hero-wrap">
                <h1 className="ds-h1">
                  Watch C code touch
                  <br />
                  real Linux memory.
                </h1>
                <p className="ds-sub">
                  CoreLens compiles your C code with <code>gcc -g -O0</code>, steps through it with{' '}
                  <strong>GDB</strong>, <strong>Valgrind Lackey</strong>, and <strong>strace</strong>, and replays
                  every box, pointer, and cache fetch.
                </p>

                <div className="ds-sheet">
                  <div className="ds-sheet-head">
                    <strong>Live Execution Pipeline</strong>
                    <span className="ds-pill-ok">100% Real Tools</span>
                  </div>
                  <div className="ds-chips">
                    <span className="ds-chip">gcc -g -O0</span>
                    <span className="ds-chip is-safe">Valgrind Lackey (loads & stores)</span>
                    <span className="ds-chip is-safe">GDB Python (live values & frames)</span>
                    <span className="ds-chip">strace (syscalls)</span>
                  </div>
                  <div className="ds-cta">
                    <button className="toolbar-btn active" onClick={() => jumpTo(0.22)}>
                      Explore Tour <ArrowRight size={14} />
                    </button>
                    <button className="toolbar-btn" onClick={() => onTryDemo('array_traversal', 'heap')}>
                      Jump to Workspace
                    </button>
                  </div>
                </div>
                <div className="ds-cue">scroll or click tabs above ↓</div>
              </div>
            </section>

            {/* Scene 2: Stack vs Heap */}
            <section className={`ds-scene ${oStackHeap > 0.2 ? 'is-live' : ''}`} style={{ opacity: oStackHeap }}>
              <h2 className="ds-h2">Stack vs. Heap — side by side.</h2>
              <p className="ds-sub">
                Switch between <strong>Heap</strong> (<code>malloc</code>) and <strong>Stack</strong> (zero{' '}
                <code>malloc</code>) implementations right from the top bar.
              </p>

              <div className="ds-split">
                <div className="ds-pane">
                  <div className="ds-sheet-head">
                    <strong>● STACK (Zero malloc)</strong>
                    <span className="ds-addr">0x7f0c00</span>
                  </div>
                  <pre className="ds-code">{`int arr[3] = {10, 20, 30};\nstruct Node root = {20, &left, &right};`}</pre>
                  <p className="ds-note">Automatic lifetime, contiguous local variables, ideal for beginners.</p>
                  <button className="toolbar-btn" onClick={() => onTryDemo('array_traversal', 'stack')}>
                    Try Stack Mode
                  </button>
                </div>

                <div className="ds-pane">
                  <div className="ds-sheet-head">
                    <strong>● HEAP (Dynamic malloc)</strong>
                    <span className="ds-addr">0x50010</span>
                  </div>
                  <pre className="ds-code">{`int *arr = malloc(N * sizeof(int));\nstruct Node *root = insert(root, 20);`}</pre>
                  <p className="ds-note">Pointer on the Stack pointing across to dynamically allocated boxes on the Heap.</p>
                  <button className="toolbar-btn active" onClick={() => onTryDemo('array_traversal', 'heap')}>
                    Try Heap Mode
                  </button>
                </div>
              </div>
            </section>

            {/* Scene 3: Array vs Linked List */}
            <section className={`ds-scene ${oCache > 0.2 ? 'is-live' : ''}`} style={{ opacity: oCache }}>
              <h2 className="ds-h2">Same O(n). Completely different hardware cost.</h2>
              <p className="ds-sub">
                Each memory fetch pulls in <strong>64 bytes</strong> (16 neighbouring ints). Arrays stream through one
                fetch; scattered linked lists jump across memory.
              </p>

              <div className="ds-split">
                <div className="ds-pane">
                  <div className="ds-sheet-head">
                    <strong>Array Traversal</strong>
                    <span className="ds-pill-ok">Low fetches</span>
                  </div>
                  <div className="ds-mini-boxes">
                    <span className="ds-box ok">0</span>
                    <span className="ds-box ok">2</span>
                    <span className="ds-box ok">4</span>
                    <span className="ds-box ok">6</span>
                    <span className="ds-box ok">8</span>
                  </div>
                  <p className="ds-note">Contiguous boxes ride in the same 64B fetch band.</p>
                </div>

                <div className="ds-pane is-new">
                  <div className="ds-sheet-head">
                    <strong>Linked List (Scattered)</strong>
                    <span className="ds-pill-bad">Frequent fetches</span>
                  </div>
                  <div className="ds-mini-boxes">
                    <span className="ds-box bad">0x50740</span>
                    <span className="ds-box bad">0x51b90</span>
                    <span className="ds-box bad">0x507e0</span>
                  </div>
                  <p className="ds-note">Pointer chasing jumps across distant pages on every step.</p>
                </div>
              </div>

              <div className="ds-cta">
                <button className="toolbar-btn active" onClick={() => onTryDemo('__compare_array_vs_list__', 'heap')}>
                  <Play size={14} /> Run Side-by-Side Comparison
                </button>
              </div>
            </section>

            {/* Scene 4: Data Structures */}
            <section className={`ds-scene ${oStructs > 0.2 ? 'is-live' : ''}`} style={{ opacity: oStructs }}>
              <h2 className="ds-h2">Automatic visualizers for every structure.</h2>
              <p className="ds-sub">
                Step line-by-line through recursion, 2D row-major flattening, binary search trees, and hash table
                chaining.
              </p>

              <div className="ds-grid-4">
                <button className="ds-card-btn" onClick={() => onTryDemo('factorial', 'heap')}>
                  <strong>Recursion</strong>
                  <span>STACK · Call Frames growing down</span>
                </button>
                <button className="ds-card-btn" onClick={() => onTryDemo('matrix', 'heap')}>
                  <strong>2D Matrix</strong>
                  <span>Logical Grid vs Flat 1D Stack</span>
                </button>
                <button className="ds-card-btn" onClick={() => onTryDemo('bst', 'heap')}>
                  <strong>Binary Search Tree</strong>
                  <span>Root + Left / Right Heap nodes</span>
                </button>
                <button className="ds-card-btn" onClick={() => onTryDemo('hash', 'heap')}>
                  <strong>Hash Table</strong>
                  <span>Buckets + Colliding chains</span>
                </button>
              </div>
            </section>

            {/* Scene 5: Custom Code */}
            <section className={`ds-scene ${oCustom > 0.2 ? 'is-live' : ''}`} style={{ opacity: oCustom }}>
              <h2 className="ds-h2">Write any C code. CoreLens adapts.</h2>
              <p className="ds-sub">
                Click <strong>Custom</strong> in the top bar, paste any C program, and CoreLens automatically detects
                your arrays, pointers, call frames, trees, or hash buckets.
              </p>
              <div className="ds-cta">
                <button className="toolbar-btn active" onClick={() => onTryDemo('__custom_code__', 'heap')}>
                  <Play size={14} /> Open Custom Editor
                </button>
              </div>
            </section>
          </div>
        </div>
      </div>

      <div className="ds-bottom">
        <span>{activeScene.label}</span>
        <span>·</span>
        <span>Esc to exit</span>
      </div>
    </div>
  );
}
