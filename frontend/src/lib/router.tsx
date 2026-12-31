// A small router on the History API: the app needs a handful of flat routes,
// and fewer third-party parts means less to qualify in a validated system.
import React, { createContext, useContext, useEffect, useState } from "react";

type RouterValue = { path: string; navigate: (to: string, how?: { replace?: boolean }) => void };
const RouterContext = createContext<RouterValue>({ path: "/", navigate: () => undefined });

export function Router({ children }: { children: React.ReactNode }) {
  const [path, setPath] = useState(window.location.pathname + window.location.search);
  useEffect(() => {
    const onPop = () => setPath(window.location.pathname + window.location.search);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  // replace: the same page with other filters. The address changes so it can be shared, but Back leaves the page.
  const navigate = (to: string, how?: { replace?: boolean }) => {
    if (to !== window.location.pathname + window.location.search) window.history[how?.replace ? "replaceState" : "pushState"]({}, "", to);
    setPath(to);
    if (!how?.replace) window.scrollTo(0, 0);
  };
  return <RouterContext.Provider value={{ path, navigate }}>{children}</RouterContext.Provider>;
}

export const useRouter = () => useContext(RouterContext);
/** The path without its query string, for matching routes. */
export const pathOnly = (path: string) => path.split("?")[0];

export function Link({ to, children, className, ...rest }:
  { to: string; children: React.ReactNode; className?: string } & React.AnchorHTMLAttributes<HTMLAnchorElement>) {
  const { navigate, path } = useRouter();
  return (
    <a href={to} className={className} aria-current={path === to ? "page" : undefined} {...rest}
       onClick={(e) => {
         if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
         e.preventDefault();
         navigate(to);
       }}>
      {children}
    </a>
  );
}
