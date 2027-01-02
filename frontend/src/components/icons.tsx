// The icon set: 20 × 20 line drawings in the text colour. An icon always stands beside a word (or its button has a
// label), so it is hidden from screen readers.
import type React from "react";

const PATHS = {
  home: "M3 9.5 10 3.5l7 6M5 8.5V16.5h4v-4.5h2v4.5h4V8.5",
  tasks: "M3.5 5.5 5 7l2.5-3M3.5 13 5 14.5 7.5 11.5M10.5 5.5h6M10.5 13h6",
  documents: "M5 2.5h6.5L15.5 6.5v11H5zM11.5 2.5v4h4M7.5 10h5.5M7.5 13h5.5",
  quality: "M10 2.5l6 2.2v4.6c0 3.8-2.5 6.7-6 8.2-3.5-1.5-6-4.4-6-8.2V4.7zM7.3 9.8l2 2 3.5-3.8",
  warehouse: "M2.5 8 10 3.5 17.5 8v9h-15zM6 17v-6h8v6M6 14h8",
  production: "M8 2.5h4M8.8 2.5v5L4 15.3A1.5 1.5 0 0 0 5.3 17.5h9.4a1.5 1.5 0 0 0 1.3-2.2L11.2 7.5v-5M6.3 12.5h7.4",
  factory: "M3 17V8.5l4 2.5V8.5l4 2.5V3.5h3l1.5 13.5zM6 14h.01M9.5 14h.01M13 14h.01",
  laboratory: "M6.5 3h7M8 3v11.5a2 2 0 0 0 4 0V3M8 9.5h4",
  engineering: "M12.8 3a4 4 0 0 0-4.6 5.4L3 13.6 6.4 17l5.2-5.2A4 4 0 0 0 17 7.2l-2.6 2.4-2.8-.9-.8-2.8z",
  analytics: "M3 17h14M5.5 14V9.5M10 14V4.5M14.5 14V7.5",
  training: "M10 4 18 7.5 10 11 2 7.5zM5 9v4.5c1.4 1.3 3 2 5 2s3.6-.7 5-2V9M18 7.5V12",
  admin: "M3 6h6M13 6h4M3 14h4M11 14h6M11 4v4M9 12v4",
  audit: "M10 5v5l3.2 2M3.2 10a6.8 6.8 0 1 0 2-4.8L3 7.2M3 3.2v4h4",
  menu: "M3 5h14M3 10h14M3 15h14",
  collapse: "M3 3.5h14v13H3zM8 3.5v13M13.5 8 11.5 10l2 2",
  expand: "M3 3.5h14v13H3zM8 3.5v13M11.5 8l2 2-2 2",
  search: "M9 3.5a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11zM13.2 13.2 17 17",
  bell: "M5 13.5V9a5 5 0 0 1 10 0v4.5l1.2 1.5H3.8zM8.3 17a1.9 1.9 0 0 0 3.4 0",
  help: "M10 2.8a7.2 7.2 0 1 1 0 14.4 7.2 7.2 0 0 1 0-14.4zM8 8a2 2 0 1 1 2.8 1.9c-.6.3-.8.7-.8 1.4M10 13.8v.2",
  user: "M10 3a3.2 3.2 0 1 1 0 6.4A3.2 3.2 0 0 1 10 3zM3.8 17c.5-3.2 3-5 6.2-5s5.7 1.8 6.2 5",
  signout: "M8.5 3.5h-5v13h5M8 10h9M14 7l3 3-3 3",
  plus: "M10 4v12M4 10h12",
  check: "M4 10.5 8 14.5 16 6",
  clock: "M10 2.8a7.2 7.2 0 1 1 0 14.4 7.2 7.2 0 0 1 0-14.4zM10 6v4.3l2.8 1.7",
  alert: "M10 3 18 16.5H2zM10 8v4M10 14v.3",
  ban: "M10 2.8a7.2 7.2 0 1 1 0 14.4 7.2 7.2 0 0 1 0-14.4zM5 5l10 10",
  pencil: "M4 16l.8-3.4L13 4.4l2.6 2.6-8.2 8.2zM11.5 6l2.6 2.6",
  dash: "M5 10h10",
  info: "M10 2.8a7.2 7.2 0 1 1 0 14.4 7.2 7.2 0 0 1 0-14.4zM10 9v5M10 6.2v.2",
  chevron: "M7.5 5l5 5-5 5",
  up: "M5.5 12 10 7.5l4.5 4.5",
  down: "M5.5 8 10 12.5 14.5 8",
  sort: "M7 8l3-3 3 3M7 12l3 3 3-3",
  back: "M12.5 5l-5 5 5 5",
  close: "M5 5l10 10M15 5 5 15",
  filter: "M3 4.5h14L11.8 11v5l-3.6-1.8V11z",
  download: "M10 3v9M6.5 9 10 12.5 13.5 9M4 16.5h12",
  zoomin: "M9 3.5a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11zM13.2 13.2 17 17M9 6.8v4.4M6.8 9h4.4",
  zoomout: "M9 3.5a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11zM13.2 13.2 17 17M6.8 9h4.4",
  fullscreen: "M3.5 7.5v-4h4M12.5 3.5h4v4M16.5 12.5v4h-4M7.5 16.5h-4v-4",
  outline: "M3.5 5h13M6.5 10h10M6.5 15h10",
  compare: "M8 3.5H3.5v13H8M12 3.5h4.5v13H12M10 2v16",
  camera: "M3 6.5h3.2L7.5 4.5h5l1.3 2H17v9.5H3zM10 8a2.9 2.9 0 1 1 0 5.8A2.9 2.9 0 0 1 10 8z",
  codes: "M3.5 7V3.5H7M13 3.5h3.5V7M16.5 13v3.5H13M7 16.5H3.5V13M7 7v6M9.3 7v6M11 7v6M13 7v6",
  upload: "M10 13V4M6.5 7.5 10 4l3.5 3.5M4 16.5h12",
  copies: "M7 6.5h9.5v11H7zM4 13.5H3.5v-11H13V3.5",
  returned: "M8 5 4 9l4 4M4 9h8a4 4 0 0 1 0 8h-2",
} as const;
export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 20, className }: { name: IconName; size?: number; className?: string }): React.ReactElement {
  return (
    <svg className={`icon${className ? ` ${className}` : ""}`} width={size} height={size} viewBox="0 0 20 20" fill="none"
         stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} />
    </svg>
  );
}
