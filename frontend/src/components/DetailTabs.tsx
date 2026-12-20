import React, { useMemo, useState } from 'react';
import type { MemOrCacheEvent, TraceStats } from '../types';

interface Props {
  timeline: MemOrCacheEvent[];
  currentIndex: number;
  stats?: TraceStats;
  realTimeMs?: number;
  perf?: Record<string, number> | null;
  showRealNames: boolean;
}

type TabKey = 'syscalls' | 'validation' | 'regions' | 'advanced';

export const DetailTabs: React.FC<Props> = ({
  timeline,
  currentIndex,
  stats,
  realTimeMs,
  perf,
  showRealNames,
}) => {
  const [tab, setTab] = useState<TabKey>('syscalls');

  const currentEvent = timeline[currentIndex] ?? null;

  const liveStats = useMemo(() => {
    let hits = 0;
    let misses = 0;
    let l2Hits = 0;
    let ramFetches = 0;
    const regionHits = { heap: 0, stack: 0, globals: 0 };
    const setActivity = new Map<number, { result: 'hit' | 'miss'; lineAddr: string; evicted?: string | null }>();
    const syscalls: MemOrCacheEvent[] = [];

    const limit = Math.min(currentIndex, timeline.length - 1);
    for (let i = 0; i <= limit; i++) {
      const ev = timeline[i];
      if (!ev) continue;
      if (ev.type === 'cache') {
        if (ev.result === 'hit') hits++;
        else {
          misses++;
          if (ev.fetched_from === 'L2') l2Hits++;
          else ramFetches++;
        }
        if (ev.region && ev.region in regionHits) {
          regionHits[ev.region]++;
        }
        if (typeof ev.set === 'number') {
          setActivity.set(ev.set, {
            result: ev.result ?? 'miss',
            lineAddr: ev.line_addr ?? '',
            evicted: ev.evicted,
          });
        }
      } else if (ev.type === 'syscall') {
        syscalls.push(ev);
      }
    }
    const total = hits + misses;
    const missRate = total > 0 ? ((misses / total) * 100).toFixed(1) : '0.0';
    return { hits, misses, l2Hits, ramFetches, total, missRate, regionHits, setActivity, syscalls };
  }, [timeline, currentIndex]);

  const numSetsToShow = Math.min(stats?.num_sets ?? 64, 64);

  return (
    <div className="detail-tabs-card">
      <div className="tabs-bar">
        <button className={tab === 'syscalls' ? 'tab active' : 'tab'} onClick={() => setTab('syscalls')}>
          {showRealNames ? `Syscalls (strace · ${liveStats.syscalls.length})` : `OS Requests (${liveStats.syscalls.length})`}
        </button>
        <button className={tab === 'validation' ? 'tab active' : 'tab'} onClick={() => setTab('validation')}>
          Simulated vs Real
        </button>
        {showRealNames && (
          <button className={tab === 'regions' ? 'tab active' : 'tab'} onClick={() => setTab('regions')}>
            Memory Regions (heap / stack)
          </button>
        )}
        <button className={tab === 'advanced' ? 'tab active' : 'tab'} onClick={() => setTab('advanced')}>
          Advanced (Cache Sets)
        </button>
      </div>

      <div className="tab-body">
        {tab === 'syscalls' && (
          <div className="syscalls-tab">
            {liveStats.syscalls.length === 0 ? (
              <div className="empty-hint">No OS calls reached yet at step {currentIndex + 1}.</div>
            ) : (
              <table className="syscall-table">
                <thead>
                  <tr>
                    <th>step</th>
                    <th>Call</th>
                    <th>Args</th>
                    <th>Return</th>
                    <th>What it did</th>
                  </tr>
                </thead>
                <tbody>
                  {liveStats.syscalls.map((sc) => (
                    <tr key={sc.t} className={currentEvent?.t === sc.t ? 'active-row' : ''}>
                      <td>{sc.t}</td>
                      <td><code>{sc.name}</code></td>
                      <td className="mono-cell">{sc.args}</td>
                      <td>{sc.ret}</td>
                      <td className="muted">{sc.note || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}

        {tab === 'validation' && (
          <div className="validation-tab">
            <div className="stats-strip">
              <div className="stat-box">
                <span className="stat-label">
                  New fetches {showRealNames ? '(Simulated L1 miss rate)' : ''}
                </span>
                <span className="stat-val">
                  {stats ? `${stats.l1_misses} of ${stats.total_accesses} (${stats.miss_rate}%)` : '—'}
                </span>
              </div>
              <div className="stat-box">
                <span className="stat-label">Real Wall Time</span>
                <span className="stat-val">{realTimeMs !== undefined ? `${realTimeMs} ms` : '—'}</span>
              </div>
              <div className="stat-box">
                <span className="stat-label">Hardware L1 Miss Rate (perf)</span>
                <span className="stat-val">
                  {perf?.real_miss_rate !== undefined ? `${perf.real_miss_rate}%` : 'N/A (no perf)'}
                </span>
              </div>
              <div className="stat-box">
                <span className="stat-label">Hardware Cycles (perf)</span>
                <span className="stat-val">{perf?.cycles ? perf.cycles.toLocaleString() : 'N/A'}</span>
              </div>
            </div>
            <p className="honesty-note">
              Model note: Simulates 16-box fetches (64B L1 lines) and omits hardware prefetchers, TLB, and out-of-order
              execution.
            </p>
          </div>
        )}

        {tab === 'regions' && showRealNames && (
          <div className="memory-tab">
            <div className="mem-bar-container">
              <div className="mem-segment globals">
                <span>globals (.data/.bss)</span>
                <strong>{liveStats.regionHits.globals} accesses</strong>
              </div>
              <div className="mem-segment heap">
                <span>heap (malloc →)</span>
                <strong>{liveStats.regionHits.heap} accesses</strong>
              </div>
              <div className="mem-arrow">···</div>
              <div className="mem-segment stack">
                <span>stack (← locals)</span>
                <strong>{liveStats.regionHits.stack} accesses</strong>
              </div>
            </div>
          </div>
        )}

        {tab === 'advanced' && (
          <div className="cache-tab">
            <div className="stats-strip">
              <div className="stat-box">
                <span className="stat-label">L1 Hits</span>
                <span className="stat-val hit">{liveStats.hits}</span>
              </div>
              <div className="stat-box">
                <span className="stat-label">L1 Misses</span>
                <span className="stat-val miss">{liveStats.misses}</span>
              </div>
              <div className="stat-box">
                <span className="stat-label">Miss Rate (live / full)</span>
                <span className="stat-val">
                  {liveStats.missRate}% <small className="muted">/ {stats?.miss_rate ?? 0}%</small>
                </span>
              </div>
              <div className="stat-box">
                <span className="stat-label">L2 Hits / RAM</span>
                <span className="stat-val">
                  {liveStats.l2Hits} / {liveStats.ramFetches}
                </span>
              </div>
            </div>

            <div className="sets-grid-label">
              L1 Cache Sets S0–S{numSetsToShow - 1} ({stats?.ways ?? 8}-way · {stats?.line_size ?? 64}B lines)
            </div>
            <div className="sets-grid">
              {Array.from({ length: numSetsToShow }, (_, sIdx) => {
                const info = liveStats.setActivity.get(sIdx);
                const isCurrentSet = currentEvent?.type === 'cache' && currentEvent.set === sIdx;
                return (
                  <div
                    key={sIdx}
                    className={`set-cell ${info ? info.result : 'empty'} ${isCurrentSet ? 'current' : ''}`}
                    title={
                      info
                        ? `Set ${sIdx}: ${info.result.toUpperCase()} (${info.lineAddr})${info.evicted ? ` evicted ${info.evicted}` : ''}`
                        : `Set ${sIdx}: unused`
                    }
                  >
                    S{sIdx}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
