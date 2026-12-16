import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import type { Role } from "@/lib/nodes";
import { Layout } from "@/components/Layout";
import Login from "@/pages/Login";
import Worklist from "@/pages/doctor/Worklist";
import StudyView from "@/pages/doctor/StudyView";
import UploadPage from "@/pages/doctor/Upload";
import HOverview from "@/pages/hadmin/Overview";
import HPrivacy from "@/pages/hadmin/Privacy";
import HOutliers from "@/pages/hadmin/Outliers";
import AuditPage from "@/pages/Audit";
import NetworkMap from "@/pages/admin/NetworkMap";
import Nodes from "@/pages/admin/Nodes";
import Training from "@/pages/admin/Training";
import Security from "@/pages/admin/Security";
import Drift from "@/pages/admin/Drift";
import Registry from "@/pages/admin/Registry";
import FineTune from "@/pages/admin/FineTune";
import Alerts from "@/pages/admin/Alerts";
import REvaluation from "@/pages/research/Evaluation";
import RXai from "@/pages/research/Xai";
import RFairness from "@/pages/research/Fairness";
import RExperiments from "@/pages/research/Experiments";

const HOME: Record<Role, string> = {
  doctor: "/worklist",
  hospital_admin: "/hadmin",
  platform_admin: "/admin",
  researcher: "/research",
};

function Guard({ roles, children, dark }: { roles: Role[]; children: JSX.Element; dark?: boolean }) {
  const { user } = useAuth();
  const loc = useLocation();
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />;
  if (!roles.includes(user.role)) return <Navigate to={HOME[user.role]} replace />;
  return <Layout dark={dark}>{children}</Layout>;
}

export default function App() {
  const { user } = useAuth();
  const D: Role[] = ["doctor"];
  const H: Role[] = ["hospital_admin"];
  const P: Role[] = ["platform_admin"];
  const R: Role[] = ["researcher"];
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/worklist" element={<Guard roles={D}><Worklist /></Guard>} />
      <Route path="/study/:id" element={<Guard roles={D} dark><StudyView /></Guard>} />
      <Route path="/upload" element={<Guard roles={D}><UploadPage /></Guard>} />
      <Route path="/hadmin" element={<Guard roles={H}><HOverview /></Guard>} />
      <Route path="/hadmin/privacy" element={<Guard roles={H}><HPrivacy /></Guard>} />
      <Route path="/hadmin/outliers" element={<Guard roles={H}><HOutliers /></Guard>} />
      <Route path="/hadmin/audit" element={<Guard roles={H}><AuditPage scope="node" /></Guard>} />
      <Route path="/admin" element={<Guard roles={P}><NetworkMap /></Guard>} />
      <Route path="/admin/nodes" element={<Guard roles={P}><Nodes /></Guard>} />
      <Route path="/admin/training" element={<Guard roles={P}><Training /></Guard>} />
      <Route path="/admin/security" element={<Guard roles={P}><Security /></Guard>} />
      <Route path="/admin/drift" element={<Guard roles={P}><Drift /></Guard>} />
      <Route path="/admin/registry" element={<Guard roles={P}><Registry /></Guard>} />
      <Route path="/admin/finetune" element={<Guard roles={P}><FineTune /></Guard>} />
      <Route path="/admin/alerts" element={<Guard roles={P}><Alerts /></Guard>} />
      <Route path="/admin/audit" element={<Guard roles={P}><AuditPage scope="aggregator" /></Guard>} />
      <Route path="/research" element={<Guard roles={R}><REvaluation /></Guard>} />
      <Route path="/research/xai" element={<Guard roles={R}><RXai /></Guard>} />
      <Route path="/research/fairness" element={<Guard roles={R}><RFairness /></Guard>} />
      <Route path="/research/experiments" element={<Guard roles={R}><RExperiments /></Guard>} />
      <Route path="*" element={<Navigate to={user ? HOME[user.role] : "/login"} replace />} />
    </Routes>
  );
}
