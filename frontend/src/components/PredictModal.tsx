import React from 'react';
import { HelpCircle, Play } from 'lucide-react';
import type { DemoQuiz } from '../types';

interface Props {
  open: boolean;
  demoTitle: string;
  quiz: DemoQuiz | null;
  selectedOption: number | null;
  onSelectOption: (idx: number) => void;
  onRunNow: () => void;
  onSkip: () => void;
}

export const PredictModal: React.FC<Props> = ({
  open,
  demoTitle,
  quiz,
  selectedOption,
  onSelectOption,
  onRunNow,
  onSkip,
}) => {
  if (!open || !quiz) return null;

  return (
    <div className="modal-backdrop" onClick={onSkip}>
      <div className="modal-panel predict-panel" onClick={(e) => e.stopPropagation()}>
        <div className="predict-head">
          <HelpCircle size={18} className="predict-icon" />
          <div>
            <div className="predict-kicker">Predict before running · {demoTitle}</div>
            <h2 className="predict-question">{quiz.question}</h2>
          </div>
        </div>

        <div className="quiz-options">
          {quiz.options.map((opt, idx) => {
            const chosen = selectedOption === idx;
            const isCorrect = idx === quiz.answer;
            let cls = 'quiz-opt';
            if (selectedOption !== null) {
              if (isCorrect) cls += ' correct';
              else if (chosen) cls += ' wrong';
            }
            return (
              <button key={idx} className={cls} onClick={() => onSelectOption(idx)}>
                {opt}
              </button>
            );
          })}
        </div>

        {selectedOption !== null && (
          <div className="quiz-feedback">
            <strong>{selectedOption === quiz.answer ? 'Spot on! ' : 'Good guess — '}</strong>
            {quiz.explanation}
          </div>
        )}

        <div className="predict-actions">
          <button className="secondary-btn" onClick={onSkip}>
            Skip & Run
          </button>
          <button className="primary-btn" onClick={onRunNow} disabled={selectedOption === null}>
            <Play size={14} /> Watch It Run
          </button>
        </div>
      </div>
    </div>
  );
};
