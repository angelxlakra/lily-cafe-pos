/** Shown while Mary's Kitchen AI is reading a recipe. One place to swap in the real loader design later. */
export default function AiWorking({ label = 'Mary’s Kitchen AI is reading your recipe…', onCancel }: { label?: string; onCancel?: () => void }) {
  return (
    <div className="ai-working" role="status" aria-live="polite">
      <div className="ai-working-box">
        {/* Placeholder spinner: replace this element with the designed animation. */}
        <span className="ai-spinner" aria-hidden="true" />
        <span>{label}</span>
        {onCancel && <button type="button" className="btn ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </div>
  );
}
