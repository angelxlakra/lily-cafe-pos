import type { RankingData, RankingRow, Scope, Tap } from '../../../api/ask';
import { inr, num } from '../format';
import { Notes, Row, signed } from '../parts';

export default function Ranking({ data, open, onOpen }: { data: RankingData; open: Scope | null; onOpen: (tap: Tap) => void }) {
  // Dishes are ranked by how many sold, categories by money: the bars show what the order is based on.
  const byCount = data.by === 'dish';
  const moving = data.order === 'rising' || data.order === 'falling';
  const unsold = data.order === 'unsold';
  const now = (row: RankingRow) => (byCount ? row.quantity : row.sales);
  const moved = (row: RankingRow) => now(row) - ((byCount ? row.previous_quantity : row.previous_sales) ?? 0);
  const size = (row: RankingRow) => Math.abs(moving ? moved(row) : now(row));
  const biggest = Math.max(1, ...data.rows.map(size));

  if (!data.rows.length) {
    const none = moving ? `Nothing ${data.order === 'rising' ? 'rose' : 'fell'} here.` : unsold ? 'Everything on the menu sold.' : 'Nothing sold here.';
    return <><p className="mt-3">{none}</p><Notes notes={data.notes} /></>;
  }
  return (
    <>
      <div className="mt-3 border-t border-neutral-border">
        {data.rows.map((row) => {
          const current = open?.kind === data.by && open.name === row.name;
          const count = `${num(row.quantity)} sold`;
          const change = byCount ? num(Math.abs(moved(row))) : inr(Math.abs(moved(row)));
          const before = byCount ? num(row.previous_quantity) : inr(row.previous_sales);
          // They all sold nothing, so there is no figure to show.
          if (unsold) return <Row key={row.name} name={row.name} current={current} onOpen={current ? undefined : () => onOpen(row.tap)} />;
          return (
            <Row
              key={row.name}
              name={row.name}
              current={current}
              figure={moving ? signed(moved(row), change) : byCount ? count : inr(row.sales)}
              sub={moving ? `${byCount ? count : inr(row.sales)}, was ${before}` : byCount ? inr(row.sales) : count}
              share={size(row) / biggest}
              onOpen={current ? undefined : () => onOpen(row.tap)}
            />
          );
        })}
      </div>
      <Notes notes={data.notes} />
    </>
  );
}
