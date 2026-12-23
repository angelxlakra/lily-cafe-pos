// Ask: one page that changes, not a chat.
//
// A question, a bar or a dish opens a page; a pill or toggle changes the one
// that is open. Pages stay in memory, so Back (ours or the phone's) shows the
// earlier one as it was, without asking the server again.

import { CaretLeft } from '@phosphor-icons/react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import { askQuestion, type Change, type Plan } from '../../api/ask';
import AnswerPage from '../../components/ask/AnswerPage';
import AskHome from '../../components/ask/AskHome';
import { addRecent, buildRequest, openPage, replacePage, type Page } from '../../components/ask/answer';
import { Sheet } from '../../components/ask/Controls';
import { Row } from '../../components/ask/parts';
import { describeApiError } from '../../utils/apiError';

type Input = { question: string } | { plan: Plan; change?: Change };

const greeting = () => {
  const hour = new Date().getHours();
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
};

const sentence = (text: string) => text[0].toUpperCase() + text.slice(1);

export default function AskView() {
  const navigate = useNavigate();
  const { state } = useLocation();
  // Marks our own history entries: after a reload the pages they point to are gone.
  const [visit] = useState(() => String(Math.random()));
  const [pages, setPages] = useState<Page[]>([]);
  const [recent, setRecent] = useState<Page[]>([]);
  const [showRecent, setShowRecent] = useState(false);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState<{ title: string; opens: boolean } | null>(null);
  const [notice, setNotice] = useState<{ text: string; retry?: () => void } | null>(null);

  const depth: number = state?.ask === visit && state.depth <= pages.length ? state.depth : 0;
  const stack = pages.slice(0, depth);
  const page: Page | undefined = stack[depth - 1];
  const opening = pending?.opens ?? false;

  const latest = useRef(0);
  const homeScroll = useRef(0);
  const scrollTo = useRef<number | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const started = useRef(false);

  // The browser's own scroll memory would override ours on Back.
  useEffect(() => {
    const before = history.scrollRestoration;
    history.scrollRestoration = 'manual';
    return () => {
      history.scrollRestoration = before;
    };
  }, []);

  // Leaving a page drops whatever it was waiting for.
  useEffect(() => {
    latest.current++;
    setPending(null);
    setNotice(null);
  }, [depth]);

  // A new page starts at its title; Back returns to where the owner was.
  useLayoutEffect(() => {
    if (!started.current) {
      started.current = true;
      return;
    }
    window.scrollTo(0, scrollTo.current ?? page?.scrollY ?? homeScroll.current);
    scrollTo.current = null;
    heading.current?.focus({ preventScroll: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [depth, opening]);

  const run = async (input: Input, title: string, opens: boolean) => {
    if (pending) return;
    const mine = ++latest.current;
    const wasAt = window.scrollY;
    const asked = 'question' in input;
    setNotice(null);
    if (opens) scrollTo.current = 0;
    setPending({ title, opens });
    const stay = (text: string, retry?: () => void) => {
      if (opens) scrollTo.current = wasAt;
      setNotice({ text, retry });
      setPending(null);
    };

    try {
      const response = await askQuestion(buildRequest(input, page ?? null));
      if (mine !== latest.current) return;
      // A tap or a change that can't be done leaves the page as it is.
      if (!asked && response.kind !== 'answer') {
        stay(response.message ?? 'That couldn’t be shown.');
        return;
      }
      const next: Page = { title: sentence(response.title ?? title), response, scrollY: 0 };
      // After a retry the words are still in the box.
      if (asked) setDraft((typed) => (typed === input.question ? '' : typed));
      if (response.kind === 'answer') setRecent((list) => addRecent(list, next));
      setPending(null);
      // The reply to "Which one did you mean?" takes that page's place.
      if (!opens || page?.response.kind === 'clarify') {
        if (opens) scrollTo.current = 0;
        setPages(replacePage(stack, next));
        return;
      }
      show(next, wasAt);
    } catch (error) {
      if (mine !== latest.current) return;
      if (asked) setDraft((typed) => typed || input.question);
      stay(describeApiError(error), () => run(input, title, opens));
    }
  };

  const show = (next: Page, wasAt: number) => {
    scrollTo.current = 0;
    if (!page) homeScroll.current = wasAt;
    setPages(openPage(stack.map((p) => (p === page ? { ...p, scrollY: wasAt } : p)), next));
    navigate('.', { state: { ask: visit, depth: depth + 1 } });
  };

  const open = (title: string, plan: Plan) => run({ plan }, title, true);
  const change = (input: Change) => page?.response.plan && run({ plan: page.response.plan, change: input }, page.title, false);
  const askFor = (question: string) => {
    const text = question.trim();
    if (!text || pending) return;
    setDraft('');
    run({ question: text }, sentence(text), true);
  };

  const response = page?.response;
  const deadEnd = !opening && response?.kind === 'unsupported';
  const cup = !opening && (!page || deadEnd);
  const said = notice && (
    <div role="alert" className="mx-auto flex max-w-[1080px] items-center justify-between gap-x-3 pb-2">
      <p>{notice.text}</p>
      {notice.retry && (
        <button type="button" className="min-h-12 shrink-0 px-2 font-medium text-coffee-brown underline" onClick={notice.retry}>
          Try again
        </button>
      )}
    </div>
  );

  return (
    <div className="ask-page mx-auto w-full max-w-[1080px] pb-28">
      <div className="flex items-center justify-between">
        {depth > 0 ? (
          <button
            type="button"
            onClick={() => navigate(-1)}
            aria-label={`Back to ${stack[depth - 2]?.title ?? 'the start'}`}
            className="flex min-h-12 items-center gap-1.5 pr-3 font-medium text-neutral-text-light"
          >
            <CaretLeft size={14} weight="bold" aria-hidden /> Back
          </button>
        ) : <span />}
        {recent.length > 0 && (
          <button type="button" aria-haspopup="dialog" onClick={() => setShowRecent(true)} className="min-h-12 pl-3 font-medium text-neutral-text-light">
            Recent
          </button>
        )}
      </div>

      <h1 ref={heading} tabIndex={-1} className={`ask-title pt-2 pb-4 break-words text-neutral-text-dark ${cup ? 'ask-cup' : ''}`}>
        {opening ? pending!.title : page?.title ?? greeting()}
      </h1>

      {opening ? (
        <p role="status" className="text-lg text-neutral-text-light">Looking…</p>
      ) : (
        <div key={depth} aria-busy={!!pending} className={`animate-fade-in ${pending ? 'opacity-60' : ''}`}>
          {!page && <AskHome onOpen={open} onAsk={askFor} />}
          {response?.kind === 'answer' && (
            <AnswerPage
              response={response}
              onOpen={open}
              onChange={change}
              onRetry={() => response.plan && run({ plan: response.plan }, page!.title, false)}
            />
          )}
          {(response?.kind === 'clarify' || deadEnd) && (
            <div className="max-w-[34em]">
              <p className="mb-4 text-xl leading-snug text-neutral-text-dark">{response!.message}</p>
              <div className="border-t border-neutral-border">
                {response!.candidates.map((c) => <Row key={c} name={c} onOpen={() => askFor(c)} />)}
                {response!.suggestions.map((s) => <Row key={s.label} name={s.label} onOpen={() => open(s.label, s.plan)} />)}
              </div>
            </div>
          )}
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          (document.activeElement as HTMLElement | null)?.blur();
          askFor(draft);
        }}
        className="fixed right-0 bottom-[var(--admin-bar)] left-[var(--admin-side)] z-30 border-t border-neutral-border bg-neutral-background px-4 py-2.5"
      >
        {/* Down here it is in view wherever the page is scrolled to. */}
        {said}
        <div className="mx-auto flex max-w-[1080px] gap-2">
          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask or change something…"
            aria-label="Ask or change something"
            enterKeyHint="go"
            autoComplete="off"
            maxLength={500}
            className="input-field min-h-12 min-w-0 flex-1"
          />
          <button type="submit" className="btn-primary" aria-disabled={!!pending || !draft.trim()}>Ask</button>
        </div>
      </form>

      {showRecent && (
        <Sheet title="Recent" onClose={() => setShowRecent(false)}>
          {(close) => recent.map((p) => (
            <Row
              key={p.title}
              name={p.title}
              sub={p.response.controls?.period}
              onOpen={() => close(() => p.title !== page?.title && !pending && show(p, window.scrollY))}
            />
          ))}
        </Sheet>
      )}
    </div>
  );
}
