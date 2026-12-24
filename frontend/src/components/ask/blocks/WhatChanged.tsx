import type { Tap, WhatChangedData } from '../../../api/ask';
import { inr } from '../format';
import { Basis, Notes, Row, signed } from '../parts';

/** Where a change came from: how many orders, then the days, dishes and hours that moved most. */
export default function WhatChanged({ data, onOpen }: { data: WhatChangedData; onOpen: (tap: Tap) => void }) {
  const movers = data.lines.filter((line) => line.change_rupees !== null);
  const said = data.lines.filter((line) => line.change_rupees === null);
  return (
    <>
      {data.sentence && <p className="mt-3">{data.sentence}</p>}
      {said.map((line) => <p key={line.kind} className="mt-3">{line.text}.</p>)}
      {movers.length > 0 && (
        <div className="mt-3 border-t border-neutral-border">
          {movers.map((line) => (
            <Row
              key={line.text}
              name={line.text}
              figure={signed(line.change_rupees!, inr(Math.abs(line.change_rupees!)))}
              onOpen={line.tap ? () => onOpen(line.tap!) : undefined}
            />
          ))}
        </div>
      )}
      <Notes notes={data.notes} />
      {movers.length > 0 && <Basis basis={data.basis} />}
    </>
  );
}
