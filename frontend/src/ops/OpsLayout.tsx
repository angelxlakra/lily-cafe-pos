import { Outlet } from 'react-router-dom';
import { currentBranch } from '../api/client';
import './ops.css';

/** The stock and staff pages' own look and branch colours, inside the admin layout. */
export default function OpsLayout() {
  return (
    <div className="ops" data-branch={currentBranch()}>
      <div className="ops-main"><Outlet /></div>
    </div>
  );
}
