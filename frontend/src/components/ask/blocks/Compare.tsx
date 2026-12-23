import type { CompareData, CompareRow, PlanBlock, Side } from '../../../api/ask';
import { changeWord } from '../answer';
import { amount, Key, Notes, Row } from '../parts';

const MEASURES = { sales: 'Sales', orders: 'Orders', quantity: 'Portions sold', average_order: 'Average order' };

export default function Compare({
  data, plan, onOpen,
}: {
  data: CompareData;
  plan?: PlanBlock;
  onOpen: (side: Side, name: string) => void;
}) {
  // Two dishes are two things, so two colours. Two periods are now and before, as on the bar chart.
  const twoThings = JSON.stringify(plan?.side_a?.scope) !== JSON.stringify(plan?.side_b?.scope);
  const colours = ['bg-chart-1', twoThings ? 'bg-chart-2' : 'bg-neutral-border'];
  return (
    <div>
      <Key items={data.sides.map((label, i) => ({ colour: colours[i], label }))} />
      <Bars rows={data.rows} colours={colours} words={!twoThings} />
      {data.per_day && (
        <>
          <p className="mt-6 text-sm text-neutral-text-light">
            These cover a different number of days, so here is an average open day:
          </p>
          <Bars rows={data.per_day} colours={colours} words={!twoThings} perDay />
        </>
      )}
      <Notes notes={data.notes} />
      {plan?.side_a && plan.side_b && (
        <div className="mt-6 border-t border-neutral-border">
          {[plan.side_a, plan.side_b].map((side, i) => (
            <Row key={i} name={data.sides[i]} sub="See its days and dishes" onOpen={() => onOpen(side, data.sides[i])} />
          ))}
        </div>
      )}
    </div>
  );
}

function Bars({ rows, colours, words, perDay }: { rows: CompareRow[]; colours: string[]; words: boolean; perDay?: boolean }) {
  return (
    <dl className="mt-4 space-y-5">
      {rows.map((row) => {
        const most = Math.max(row.a, row.b, 1);
        return (
          <div key={row.measure}>
            <dt className="mb-1.5 text-[15px] font-semibold text-neutral-text-light">
              {MEASURES[row.measure]}
              {perDay && ' a day'}
              {words && <span className="font-normal">, {changeWord(row.change, row.change_pct)}</span>}
            </dt>
            {[row.a, row.b].map((value, i) => (
              <dd key={i} className="my-1.5 grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 font-semibold text-neutral-text-dark tabular-nums">
                <span
                  className={`h-7 min-w-1 rounded-r-md transition-[width] duration-200 ease-settle motion-reduce:transition-none ${colours[i]}`}
                  style={{ width: `${(value / most) * 100}%` }}
                />
                {amount(value, row.unit)}
              </dd>
            ))}
          </div>
        );
      })}
    </dl>
  );
}
