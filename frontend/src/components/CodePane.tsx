import React, { useEffect, useRef, useState } from 'react';
import { Code2, Eye } from 'lucide-react';

interface Props {
  code: string;
  onChange: (newCode: string) => void;
  activeLine: number | null | undefined;
  locals?: Record<string, string>;
  isPlaying: boolean;
  editing?: boolean;
  onToggleEditing?: (next: boolean) => void;
}

export const CodePane: React.FC<Props> = ({
  code,
  onChange,
  activeLine,
  locals,
  isPlaying,
  editing: controlledEditing,
  onToggleEditing,
}) => {
  const [internalEditing, setInternalEditing] = useState(false);
  const editing = controlledEditing !== undefined ? controlledEditing : internalEditing;
  const setEditing = (val: boolean) => {
    if (onToggleEditing) onToggleEditing(val);
    else setInternalEditing(val);
  };
  const linesContainerRef = useRef<HTMLDivElement | null>(null);
  const activeLineRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const container = linesContainerRef.current;
    const row = activeLineRef.current;
    if (!editing && activeLine && container && row) {
      const rowTop = row.offsetTop;
      const rowBottom = rowTop + row.offsetHeight;
      const viewTop = container.scrollTop;
      const viewBottom = viewTop + container.clientHeight;
      if (rowTop < viewTop || rowBottom > viewBottom) {
        container.scrollTo({
          top: Math.max(0, rowTop - container.clientHeight / 2),
          behavior: isPlaying ? 'auto' : 'smooth',
        });
      }
    }
  }, [activeLine, editing, isPlaying]);

  const lines = code.split('\n');
  const localEntries = locals ? Object.entries(locals) : [];

  return (
    <div className="code-pane">
      <div className="pane-header">
        <div className="pane-title">
          <Code2 size={15} />
          <span>program.c</span>
          {activeLine ? <span className="line-pill">Line {activeLine}</span> : null}
        </div>
        <button
          type="button"
          className="mode-toggle-btn"
          onClick={() => setEditing(!editing)}
          title={editing ? 'Switch to trace-highlight view' : 'Edit C source code'}
        >
          {editing ? (
            <>
              <Eye size={13} /> Trace View
            </>
          ) : (
            <>
              <Code2 size={13} /> Edit C
            </>
          )}
        </button>
      </div>

      {editing ? (
        <textarea
          className="code-textarea"
          value={code}
          onChange={(e) => onChange(e.target.value)}
          spellCheck={false}
        />
      ) : (
        <div
          ref={linesContainerRef}
          className="code-lines-view"
          onDoubleClick={() => setEditing(true)}
          title="Double-click to edit"
        >
          {lines.map((ln, idx) => {
            const lineNum = idx + 1;
            const isActive = activeLine === lineNum;
            return (
              <div
                key={lineNum}
                ref={isActive ? activeLineRef : null}
                className={`code-line-row ${isActive ? 'active' : ''}`}
              >
                <span className="code-ln">{lineNum}</span>
                <pre className="code-text">{ln || ' '}</pre>
              </div>
            );
          })}
        </div>
      )}

      {/* Live Variable Watch (from GDB) */}
      <div className="live-vars-panel">
        <div className="live-vars-head">Live Variables</div>
        {localEntries.length === 0 ? (
          <div className="empty-hint">Step through the program to watch variables update live.</div>
        ) : (
          <div className="live-vars-list">
            {localEntries.map(([name, val]) => (
              <div key={name} className="live-var-row">
                <span className="live-var-name">{name}</span>
                <span className="live-var-eq">=</span>
                <code className="live-var-val">{val}</code>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
