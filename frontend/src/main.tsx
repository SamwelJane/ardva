import React from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Console } from "./console/Console";
import { Downloads } from "./lib/downloads";
import "./styles/app.css";
import "./styles/records.css";
import "./styles/analytics.css";
import "./styles/designer.css";
import "./styles/branding.css";
import "./styles/codes.css";
import "./styles/sop.css";

// The Ardva console is a workspace of its own, with its own accounts and session.
const ardva = /^\/console(\/|$)/.test(window.location.pathname);
createRoot(document.getElementById("root") as HTMLElement).render(<React.StrictMode><Downloads />{ardva ? <Console /> : <App />}</React.StrictMode>);
