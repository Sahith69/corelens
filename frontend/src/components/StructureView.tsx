import React from 'react';
import type { BstNodeInfo, GdbStep } from '../types';

interface Props {
  viewType: 'call_frames' | 'matrix_2d' | 'bst_tree' | 'hash_table' | 'linked_list';
  step: GdbStep | null;
}

export const StructureView: React.FC<Props> = ({ viewType, step }) => {
  if (!step) {
    return (
      <div className="mem-card">
        <div className="mem-card-empty">Press Run or Step to inspect execution.</div>
      </div>
    );
  }

  if (viewType === 'call_frames') {
    const frames = step.frames ?? [];
    return (
      <div className="mem-card">
        <div className="mem-card-header">
          <div className="mem-card-title">
            <strong>STACK · Call Frames</strong>
          </div>
        </div>
        <div className="frames-layout">
          <div className="stack-grows-axis">
            <span>Stack grows down</span>
            <span className="axis-arrow">↓</span>
          </div>
          <div className="frames-list">
            {frames.map((fr, idx) => {
              const isLeafReturn =
                idx === frames.length - 1 && fr.args.includes('n=1') && (step.line === 4 || step.line === 5);
              return (
                <div key={`${fr.name}-${fr.addr}-${idx}`} className="call-frame-card">
                  <div className="call-frame-head">
                    <strong>
                      {fr.name}({fr.args})
                    </strong>
                    <span className="call-frame-addr">{fr.addr}</span>
                  </div>
                  <div className="call-frame-body">
                    {fr.args ? <code>{fr.args.replace('=', ' = ')}</code> : <code>main frame</code>}
                    {isLeafReturn && <span className="returns-pill">returns 1</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  if (viewType === 'matrix_2d') {
    const mat = step.matrix_2d;
    if (!mat) {
      return (
        <div className="mem-card">
          <div className="mem-card-empty">Step to `int mat[2][3]` to see the 2D layout.</div>
        </div>
      );
    }
    const baseInt = parseInt(mat.base_addr, 16) || 0x7f0c00;
    const fmtAddr = (idx: number) => `0x${(baseInt + idx * 4).toString(16)}`;
    const rowThemes = ['row-green', 'row-blue', 'row-amber', 'row-purple'];
    const memThemes = ['stack', 'heap', 'globals', 'purple'];

    return (
      <div className="memory-cards-stage">
        <div className="mem-card">
          <div className="mem-card-header">
            <div className="mem-card-title">
              <strong>
                Logical Grid ({mat.rows} × {mat.cols})
              </strong>
            </div>
          </div>
          <div className="logical-grid-scroll">
            <div className="logical-grid-wrap">
              <div className="logical-grid-row head">
                <div className="logical-row-lbl" />
                <div
                  className="logical-col-headers"
                  style={{ gridTemplateColumns: `repeat(${mat.cols}, minmax(44px, 1fr))` }}
                >
                  {Array.from({ length: mat.cols }, (_, c) => (
                    <div key={c} className="logical-col-hdr">
                      Col {c}
                    </div>
                  ))}
                </div>
              </div>
              {mat.values.map((rowVals, rIdx) => (
                <div key={rIdx} className="logical-grid-row">
                  <div className="logical-row-lbl">Row {rIdx}</div>
                  <div
                    className={`logical-row-cells ${rowThemes[rIdx % rowThemes.length]}`}
                    style={{ gridTemplateColumns: `repeat(${mat.cols}, minmax(44px, 1fr))` }}
                  >
                    {rowVals.map((val, cIdx) => (
                      <div key={cIdx} className="logical-cell">
                        {val}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="mem-card">
          <div className="mem-card-header">
            <div className="mem-card-title">
              <strong>Actual Memory · STACK</strong>
            </div>
          </div>
          <div className="flat-matrix-wrap">
            {mat.values.map((rowVals, rIdx) => (
              <div key={rIdx} className="flat-matrix-group">
                <div className="flat-row-bracket">Row {rIdx}</div>
                <div className="mem-boxes-strip flat-strip">
                  {rowVals.map((val, cIdx) => {
                    const flatIdx = rIdx * mat.cols + cIdx;
                    return (
                      <div key={cIdx} className="mem-slot compact contiguous">
                        <div className="mem-slot-addr">{fmtAddr(flatIdx)}</div>
                        <div className={`mem-slot-box compact ${memThemes[rIdx % memThemes.length]}`}>
                          {val}
                        </div>
                        <div className="mem-slot-name">
                          {mat.name}[{rIdx}][{cIdx}]
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (viewType === 'bst_tree') {
    const bst = step.bst;
    const nodeByAddr = new Map<string, BstNodeInfo>();
    for (const n of bst?.nodes ?? []) {
      nodeByAddr.set(n.addr, n);
    }
    const rootNode = bst?.root_addr ? nodeByAddr.get(bst.root_addr) ?? null : null;
    const renderSubtree = (node: BstNodeInfo, depth: number = 0): React.ReactNode => {
      if (depth > 4) return null;
      const lChild = node.L ? nodeByAddr.get(node.L) ?? null : null;
      const rChild = node.R ? nodeByAddr.get(node.R) ?? null : null;
      return (
        <div className="bst-subtree">
          <div className="bst-node-wrap">
            <div className="bst-node-addr">{node.addr}</div>
            <div className="bst-node-card">
              <div className="bst-node-val">val: {node.val}</div>
              <div className="bst-node-ptrs">
                <span>L: {node.L ?? 'NULL'}</span>
                <span>R: {node.R ?? 'NULL'}</span>
              </div>
            </div>
          </div>
          {(lChild || rChild) && (
            <>
              <div className="bst-branches">
                <span className={lChild ? 'branch-line active' : 'branch-line'} />
                <span className={rChild ? 'branch-line active' : 'branch-line'} />
              </div>
              <div className="bst-level children">
                <div>{lChild ? renderSubtree(lChild, depth + 1) : <div className="bst-null">NULL</div>}</div>
                <div>{rChild ? renderSubtree(rChild, depth + 1) : <div className="bst-null">NULL</div>}</div>
              </div>
            </>
          )}
        </div>
      );
    };

    return (
      <div className="memory-cards-stage">
        <div className="mem-card stack">
          <div className="mem-card-header">
            <div className="mem-card-title">
              <strong>STACK · main()</strong>
            </div>
          </div>
          <div className="bst-stack-box">
            <div className="mem-slot">
              <div className="mem-slot-name" style={{ marginTop: 0, marginBottom: 4 }}>
                <strong>root</strong>
              </div>
              <div className="mem-slot-box heap" style={{ borderRadius: 7 }}>
                {bst?.root_addr ?? 'NULL'}
              </div>
              <div className="mem-slot-addr" style={{ marginTop: 4 }}>
                {bst?.stack_addr ?? '0x7f0c18'}
              </div>
            </div>
          </div>
        </div>

        <div className="mem-card heap">
          <div className="mem-card-header">
            <div className="mem-card-title">
              <strong>HEAP · Tree Nodes</strong>
            </div>
          </div>
          {!rootNode ? (
            <div className="mem-card-empty">Tree is empty (`root == NULL`).</div>
          ) : (
            <div className="bst-tree-layout">{renderSubtree(rootNode)}</div>
          )}
        </div>
      </div>
    );
  }

  if (viewType === 'linked_list') {
    const ll = step.linked_list;
    const nodes = ll?.nodes ?? [];
    return (
      <div className="mem-card">
        <div className="mem-card-header">
          <div className="mem-card-title">
            <strong>LINKED LIST · Nodes & Pointers</strong>
          </div>
          {ll?.curr_addr !== undefined && ll?.curr_addr !== null && (
            <span className="cache-meta-pill">curr = {ll.curr_addr}</span>
          )}
        </div>
        {nodes.length === 0 ? (
          <div className="mem-card-empty">Step through the program to build the linked list.</div>
        ) : (
          <div
            className="hash-chain ll-chain-movable"
            style={{ padding: '12px 4px' }}
            title="Scroll horizontally to move along the linked list"
          >
            {nodes.map((node, idx) => (
              <React.Fragment key={`${node.addr}-${idx}`}>
                {idx > 0 && <span className="chain-arrow">──▶</span>}
                <div className="hash-node-wrap">
                  <div className="mem-slot-addr">{node.addr}</div>
                  <div
                    className={`hash-node-card ${node.is_curr ? 'active-ll-node' : ''}`}
                    style={
                      node.is_curr
                        ? { borderColor: '#16a34a', background: '#f0fdf4', boxShadow: '0 0 0 2px #bbf7d0' }
                        : undefined
                    }
                  >
                    {node.label && (
                      <div style={{ fontSize: '0.7rem', color: '#64748b', fontWeight: 700 }}>{node.label}</div>
                    )}
                    <div>
                      <strong>data:</strong> {node.data}
                    </div>
                    <div>
                      <strong>next:</strong> {node.next ?? 'NULL'}
                    </div>
                  </div>
                </div>
              </React.Fragment>
            ))}
            <span className="chain-arrow">──▶</span>
            <div className="bst-null">NULL</div>
          </div>
        )}
      </div>
    );
  }

  // hash_table
  const buckets = step.hash_table?.buckets ?? [];
  return (
    <div className="mem-card">
      <div className="mem-card-header">
        <div className="mem-card-title">
          <strong>HEAP · Buckets + Chains</strong>
        </div>
      </div>
      {buckets.length === 0 ? (
        <div className="mem-card-empty">Step through `insert(...)` to populate hash buckets.</div>
      ) : (
        <div className="hash-rows">
          {buckets.map((b) => (
            <div key={b.idx} className="hash-row">
              <div className="hash-bucket-col">
                <div className="mem-slot-addr">{b.addr}</div>
                <div className={`hash-bucket-box ${b.head ? 'filled' : ''}`}>{b.head ?? 'NULL'}</div>
                <div className="mem-slot-name">bucket[{b.idx}]</div>
              </div>

              {b.chain.length > 0 && (
                <div className="hash-chain">
                  {b.chain.map((node) => (
                    <React.Fragment key={node.addr}>
                      <span className="chain-arrow">──▶</span>
                      <div className="hash-node-wrap">
                        <div className="mem-slot-addr">{node.addr}</div>
                        <div className="hash-node-card">
                          <div>key: {node.key}</div>
                          {node.val !== null && node.val !== undefined && <div>val: {node.val}</div>}
                          <div>next: {node.next ?? 'NULL'}</div>
                        </div>
                      </div>
                    </React.Fragment>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
