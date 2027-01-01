import { type ComponentType, lazy } from "react";

const loaders: Record<string, () => Promise<Record<string, ComponentType>>> = {
  "/diabetes": () => import("./pages/DiabetesPage") as Promise<Record<string, ComponentType>>,
  "/integrasi": () => import("./pages/IntegrasiPage") as Promise<Record<string, ComponentType>>,
  "/keuangan": () => import("./pages/KeuanganPage") as Promise<Record<string, ComponentType>>,
  "/sdm": () => import("./pages/SdmPage") as Promise<Record<string, ComponentType>>,
  "/rujukan": () => import("./pages/RujukanPage") as Promise<Record<string, ComponentType>>,
  "/pemantauan": () => import("./pages/PemantauanPage") as Promise<Record<string, ComponentType>>,
  "/farmasi": () => import("./pages/FarmasiPage") as Promise<Record<string, ComponentType>>,
};

const _prefetched = new Set<string>();

export function prefetchRoute(path: string) {
  if (_prefetched.has(path)) return;
  const loader = loaders[path];
  if (!loader) return;
  _prefetched.add(path);
  loader().catch(() => _prefetched.delete(path));
}

export function lazyPage(path: string, exportName: string) {
  return lazy(() =>
    loaders[path]().then((mod) => ({ default: mod[exportName] }))
  );
}
