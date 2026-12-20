import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { MemOrCacheEvent } from '../types';

interface Props {
  title?: string;
  timeline: MemOrCacheEvent[];
  currentIndex: number;
  lineSize: number;
  showCacheInfo?: boolean;
}

interface BoxItem {
  addr: string;
  offset: string;
  lineAddr: string;
  name: string;
  value: string;
  pointsTo: string | null;
  lastResult: 'hit' | 'miss';
  region: 'heap' | 'stack' | 'globals';
  order: number;
}

interface ArrowGeom {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  cx1: number;
  cy1: number;
  cx2: number;
  cy2: number;
  label: string;
}

export const MemoryCards: React.FC<Props> = ({
  title,
  timeline,
  currentIndex,
  lineSize,
  showCacheInfo = false,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const boxRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const stripRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const dragState = useRef<{ el: HTMLDivElement; startX: number; scrollLeft: number } | null>(null);
  const [arrows, setArrows] = useState<ArrowGeom[]>([]);

  const clampedIdx = timeline.length > 0 ? Math.min(currentIndex, timeline.length - 1) : -1;
  const currentEvent = clampedIdx >= 0 ? timeline[clampedIdx] : null;

  const {
    heapBoxes,
    stackBoxes,
    globalsBoxes,
    activeAddr,
    newFetches,
    totalReads,
    activeExplanation,
    activeResult,
  } = useMemo(() => {
    const map = new Map<string, BoxItem>();
    let fetches = 0;
    let reads = 0;
    let curAddr: string | null = null;
    let curResult: 'hit' | 'miss' | 'syscall' | 'idle' = 'idle';
    let curExpl = '';

    for (let i = 0; i <= clampedIdx; i++) {
      const ev = timeline[i];
      if (!ev) continue;

      if (ev.type === 'syscall') {
        if (i === clampedIdx) {
          curResult = 'syscall';
          curExpl = ev.explanation ?? `OS call: ${ev.name}`;
        }
        continue;
      }

      if (ev.type !== 'cache' || !ev.addr || !ev.line_addr) continue;

      const isHit = ev.result === 'hit';
      reads++;
      if (!isHit) fetches++;

      const offset = ev.offset ?? ev.addr;
      const existing = map.get(ev.addr);
      const name = ev.var_name || existing?.name || offset;
      const val = ev.value || existing?.value || `${ev.size ?? 4}B`;
      const pointsTo = ev.points_to ?? existing?.pointsTo ?? null;

      map.set(ev.addr, {
        addr: ev.addr,
        offset,
        lineAddr: ev.line_addr,
        name,
        value: val,
        pointsTo,
        lastResult: isHit ? 'hit' : 'miss',
        region: ev.region ?? 'heap',
        order: existing?.order ?? map.size,
      });

      curAddr = ev.addr;
      curResult = isHit ? 'hit' : 'miss';
      curExpl = ev.beginner_explanation ?? ev.explanation ?? '';
    }

    if (currentEvent?.type === 'mem' && currentEvent.addr) {
      const nextEv = timeline[clampedIdx + 1];
      if (nextEv?.type === 'cache' && nextEv.addr) {
        curAddr = nextEv.addr;
        curResult = nextEv.result === 'hit' ? 'hit' : 'miss';
        curExpl = nextEv.beginner_explanation ?? nextEv.explanation ?? '';
      }
    }

    const all = Array.from(map.values());
    const heap = all.filter((b) => b.region === 'heap').sort((a, b) => a.order - b.order);
    const stack = all.filter((b) => b.region === 'stack').sort((a, b) => a.order - b.order);
    const globals = all.filter((b) => b.region === 'globals').sort((a, b) => a.order - b.order);

    return {
      heapBoxes: heap,
      stackBoxes: stack,
      globalsBoxes: globals,
      activeAddr: curAddr,
      newFetches: fetches,
      totalReads: reads,
      activeExplanation: curExpl,
      activeResult: curResult,
    };
  }, [timeline, clampedIdx, currentEvent]);

  const recomputeArrows = useMemo(
    () => () => {
      const container = containerRef.current;
      if (!container) return;
      const cRect = container.getBoundingClientRect();

      const offsetToEl = new Map<string, HTMLDivElement>();
      const allDisplayed = [...heapBoxes, ...stackBoxes, ...globalsBoxes];
      for (const box of allDisplayed) {
        const el = boxRefs.current.get(box.addr);
        if (el) offsetToEl.set(box.offset, el);
      }

      const computed: ArrowGeom[] = [];
      for (const box of allDisplayed) {
        if (!box.pointsTo) continue;
        const srcEl = boxRefs.current.get(box.addr);
        const dstEl = offsetToEl.get(box.pointsTo);
        if (!srcEl || !dstEl || srcEl === dstEl) continue;

        const s = srcEl.getBoundingClientRect();
        const d = dstEl.getBoundingClientRect();

        // Start cleanly from inside the pointer address box
        const x1 = s.left + s.width / 2 - cRect.left;
        const y1 = s.top + s.height * 0.28 - cRect.top;

        // Point directly at the exact border of the target data box
        const sameRow = Math.abs(s.top - d.top) < 28;
        let x2 = d.left + d.width / 2 - cRect.left;
        let y2: number;
        let cx1 = x1;
        let cy1: number;
        let cx2 = x2;
        let cy2: number;

        if (sameRow) {
          x2 = d.left > s.left ? d.left - cRect.left : d.right - cRect.left;
          y2 = d.top + d.height / 2 - cRect.top;
          const arcLift = 34;
          cy1 = y1 - arcLift;
          cy2 = y2 - arcLift;
        } else if (s.top > d.bottom) {
          // Source is below target (e.g. Stack -> Heap): end on target's bottom border
          y2 = d.bottom - cRect.top;
          const midY = (y1 + y2) / 2;
          cy1 = midY;
          cy2 = midY;
        } else {
          // Source is above target: end on target's top border
          y2 = d.top - cRect.top;
          const midY = (y1 + y2) / 2;
          cy1 = midY;
          cy2 = midY;
        }

        computed.push({
          x1,
          y1,
          x2,
          y2,
          cx1,
          cy1,
          cx2,
          cy2,
          label: box.name,
        });
      }
      setArrows((prev) => {
        if (
          prev.length === computed.length &&
          prev.every(
            (p, idx) =>
              Math.abs(p.x1 - computed[idx].x1) < 0.5 &&
              Math.abs(p.y1 - computed[idx].y1) < 0.5 &&
              Math.abs(p.x2 - computed[idx].x2) < 0.5 &&
              Math.abs(p.y2 - computed[idx].y2) < 0.5
          )
        ) {
          return prev;
        }
        return computed;
      });
    },
    [heapBoxes, stackBoxes, globalsBoxes]
  );

  useLayoutEffect(() => {
    recomputeArrows();
  }, [recomputeArrows]);

  useEffect(() => {
    window.addEventListener('resize', recomputeArrows);
    return () => window.removeEventListener('resize', recomputeArrows);
  }, [recomputeArrows]);

  // Keep the active box centered inside its own horizontal strip (without scrolling the page)
  useEffect(() => {
    if (!activeAddr) return;
    const boxEl = boxRefs.current.get(activeAddr);
    const stripEl = boxEl?.closest('.mem-boxes-strip') as HTMLDivElement | null;
    if (!boxEl || !stripEl) return;
    const targetLeft = boxEl.offsetLeft - stripEl.clientWidth / 2 + boxEl.clientWidth / 2;
    stripEl.scrollTo({ left: Math.max(0, targetLeft), behavior: 'smooth' });
  }, [activeAddr]);

  const setBoxRef = (addr: string) => (el: HTMLDivElement | null) => {
    if (el) boxRefs.current.set(addr, el);
    else boxRefs.current.delete(addr);
  };

  const setStripRef = (variant: string) => (el: HTMLDivElement | null) => {
    if (el) stripRefs.current.set(variant, el);
    else stripRefs.current.delete(variant);
  };

  const handleStripMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    dragState.current = { el, startX: e.pageX - el.offsetLeft, scrollLeft: el.scrollLeft };
  };

  const handleStripMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const st = dragState.current;
    if (!st) return;
    e.preventDefault();
    const x = e.pageX - st.el.offsetLeft;
    st.el.scrollLeft = st.scrollLeft - (x - st.startX);
    recomputeArrows();
  };

  const handleStripMouseUp = () => {
    dragState.current = null;
  };

  const arrayBase = (name: string): string | null => {
    const m = /^([a-zA-Z_][a-zA-Z0-9_]*)\[\d+\]$/.exec(name);
    return m ? m[1] : null;
  };

  const renderBoxGroup = (
    boxes: BoxItem[],
    variant: 'heap' | 'stack' | 'globals',
    heading: string,
    emptyText: string
  ) => {
    const isCollapsedHeap = variant === 'heap' && boxes.length === 0;
    return (
      <div className={`mem-card ${variant} ${isCollapsedHeap ? 'collapsed' : ''}`}>
        <div className="mem-card-header">
          <div className="mem-card-title">
            <span className={`region-dot ${variant}`} />
            <strong>{heading}</strong>
            <span
              className="sim-addr-pill"
              title="Addresses shown above boxes are normalized offsets for display; real ASLR addresses printed in Output vary per run."
            >
              Simulated
            </span>
          </div>
          {isCollapsedHeap ? (
            <span className="mem-card-empty-inline">{emptyText}</span>
          ) : (
            variant === 'heap' &&
            showCacheInfo && (
              <span className="cache-meta-pill">
                {newFetches} fetches / {totalReads} reads ({Math.floor(lineSize / 4)} per fetch)
              </span>
            )
          )}
        </div>

        {!isCollapsedHeap &&
          (boxes.length === 0 ? (
            <div className="mem-card-empty">{emptyText}</div>
          ) : (
            <div
              ref={setStripRef(variant)}
              className="mem-boxes-strip movable"
              onScroll={recomputeArrows}
              onMouseDown={handleStripMouseDown}
              onMouseMove={handleStripMouseMove}
              onMouseUp={handleStripMouseUp}
              onMouseLeave={handleStripMouseUp}
              title={boxes.length > 6 ? 'Drag or scroll horizontally to move across boxes' : undefined}
            >
              {boxes.map((box, idx) => {
                const isActive = box.addr === activeAddr && activeResult !== 'syscall';
                const prev = idx > 0 ? boxes[idx - 1] : null;
                const sameArray =
                  prev !== null &&
                  arrayBase(prev.name) !== null &&
                  arrayBase(prev.name) === arrayBase(box.name);
                const isContiguousPrev =
                  prev !== null &&
                  sameArray &&
                  parseInt(box.addr, 16) - parseInt(prev.addr, 16) <= 8;
                return (
                  <div
                    key={box.addr}
                    className={`mem-slot ${isContiguousPrev ? 'contiguous' : 'separated'}`}
                  >
                    <div className="mem-slot-addr">{box.offset}</div>
                    <div
                      ref={setBoxRef(box.addr)}
                      className={`mem-slot-box ${variant} ${isActive ? 'active' : ''} ${
                        showCacheInfo ? (box.lastResult === 'hit' ? 'cache-hit' : 'cache-miss') : ''
                      }`}
                      title={`${box.name} @ ${box.offset} = ${box.value}`}
                    >
                      {box.value}
                    </div>
                    <div className="mem-slot-name">{box.name}</div>
                  </div>
                );
              })}
            </div>
          ))}
      </div>
    );
  };

  return (
    <div className="memory-cards-stage" ref={containerRef}>
      {title && (
        <div className="stage-banner">
          <span>{title}</span>
          {showCacheInfo && (
            <span className="stage-cache-summary">
              new fetches: <strong>{newFetches}</strong> of <strong>{totalReads}</strong> reads
            </span>
          )}
        </div>
      )}

      {/* Curved pointer arrows overlay */}
      {arrows.length > 0 && (
        <svg className="pointer-arrows-svg" aria-hidden="true">
          <defs>
            <marker
              id="ptr-arrowhead"
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0,1 L7,4 L0,7 Z" fill="#2563eb" />
            </marker>
          </defs>
          {arrows.map((a, idx) => (
            <g key={idx}>
              <circle cx={a.x1} cy={a.y1} r="3.5" fill="#2563eb" />
              <path
                d={`M ${a.x1} ${a.y1} C ${a.cx1} ${a.cy1}, ${a.cx2} ${a.cy2}, ${a.x2} ${a.y2}`}
                fill="none"
                stroke="#2563eb"
                strokeWidth="1.75"
                markerEnd="url(#ptr-arrowhead)"
              />
            </g>
          ))}
        </svg>
      )}

      {renderBoxGroup(
        heapBoxes,
        'heap',
        'HEAP · Dynamic Memory',
        'No heap allocations yet (malloc / calloc appears here).'
      )}

      {renderBoxGroup(
        stackBoxes,
        'stack',
        'STACK · main()',
        'Step through main() to see local variables appear.'
      )}

      {globalsBoxes.length > 0 &&
        renderBoxGroup(globalsBoxes, 'globals', 'GLOBALS · Static Memory', '')}

      {showCacheInfo && activeExplanation && (
        <div className={`cache-caption-bar ${activeResult}`}>{activeExplanation}</div>
      )}
    </div>
  );
};
