"""
ARKANOS ENERGY OS v5.0-ENTERPRISE — Enterprise Multi-Module UI/UX & Design System

Architecture:
- Brand Palette: Primary Gold #C49230, Light Gold #E8D5AA, Pale Gold #F8F4EA,
  Main #FFFFFF, Secondary #F3F4F6, Text #252525 / #777777, Border #E8E5DF
- Distinct Semantic Status Tokens (Success, Warning, Error, Info — never overloaded by brand gold)
- Desktop Collapsible RTL Sidebar + Minimal 64px Top Header + Responsive Mobile Drawer
- 12 Dedicated Hash-Routed Module Pages (zero monolithic single-page overload, zero fake data):
  #overview, #deals, #suppliers, #payments, #accounts, #receivables,
  #gl, #fx, #trips, #fleet, #intelligence, #security
"""

import re
from ui_i18n import build_i18n_js

_RAW_UI_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23C49230' stroke-width='2'%3E%3Cpolygon points='12 2 2 7 12 12 22 7 12 2'/%3E%3Cpolyline points='2 17 12 22 22 17'/%3E%3Cpolyline points='2 12 12 17 22 12'/%3E%3C/svg%3E" />
  <title>ARKANOS ENERGY OS 5.0-ENTERPRISE</title>
  <style>
    :root {
      /* Official Brand Palette */
      --gold: #C49230;
      --gold-hover: #AD7E24;
      --gold-text: #8F6618;
      --gold-light: #E8D5AA;
      --gold-pale: #F8F4EA;
      --bg-main: #FFFFFF;
      --bg-sec: #F3F4F6;
      --text-main: #252525;
      --text-sec: #777777;
      --border: #E8E5DF;

      /* Distinct Semantic Status Tokens (Section 8) */
      --ok-bg: #F0FDF4;
      --ok-text: #166534;
      --ok-border: #BBF7D0;
      --warn-bg: #FFFBEB;
      --warn-text: #B45309;
      --warn-border: #FDE68A;
      --err-bg: #FEF2F2;
      --err-text: #B91C1C;
      --err-border: #FECACA;
      --info-bg: #EFF6FF;
      --info-text: #1D4ED8;
      --info-border: #BFDBFE;

      /* Elevation, Radii & Layout Tokens */
      --shadow-xs: 0 1px 2px rgba(37, 37, 37, 0.04);
      --shadow-sm: 0 2px 8px rgba(37, 37, 37, 0.05);
      --shadow-md: 0 8px 24px rgba(37, 37, 37, 0.07);
      --shadow-gold: 0 4px 12px rgba(196, 146, 48, 0.22);
      --r-sm: 8px;
      --r-md: 12px;
      --r-lg: 16px;
      --sidebar-w: 264px;
      --header-h: 64px;
    }

    * { box-sizing: border-box; }
    html, body { margin: 0; padding: 0; overflow-x: hidden; }
    body {
      font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Tahoma, Arial, sans-serif;
      background: var(--bg-sec);
      color: var(--text-main);
      font-size: 13.5px;
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }
    .hidden { display: none !important; }
    .cur-chip { display: inline-block; direction: ltr; unicode-bidi: isolate; }

    /* Consistent Line Icon System */
    .ico {
      width: 18px; height: 18px;
      stroke: currentColor; fill: none;
      stroke-width: 1.75; stroke-linecap: round; stroke-linejoin: round;
      flex-shrink: 0; vertical-align: middle;
    }
    .ico-sm { width: 15px; height: 15px; }
    .ico-lg { width: 22px; height: 22px; }

    /* ==================== LOGIN SCREEN ==================== */
    .login-stage {
      min-height: 100vh;
      display: flex; align-items: center; justify-content: center;
      padding: 20px;
      background: radial-gradient(circle at top right, var(--gold-pale) 0%, var(--bg-sec) 55%);
    }
    #login_box {
      width: min(420px, 100%);
      background: var(--bg-main);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 34px 30px;
      box-shadow: 0 18px 42px rgba(37, 37, 37, 0.08);
    }
    .login-emblem {
      width: 54px; height: 54px; border-radius: 14px;
      background: var(--gold-pale); border: 1.5px solid var(--gold-light);
      color: var(--gold); display: flex; align-items: center; justify-content: center;
      margin-bottom: 16px;
    }
    #login_box h2 { margin: 0 0 4px 0; font-size: 21px; font-weight: 700; }
    .login-sub {
      font-size: 12.5px; color: var(--text-sec);
      margin-bottom: 22px; padding-bottom: 16px; border-bottom: 1px solid var(--border);
    }

    /* ==================== ENTERPRISE APP SHELL ==================== */
    .app-shell {
      display: flex;
      min-height: 100vh;
      width: 100%;
    }

    /* Sidebar (RTL start = right) */
    .sidebar {
      width: var(--sidebar-w);
      background: var(--bg-main);
      border-inline-end: 1px solid var(--border);
      display: flex; flex-direction: column;
      position: fixed; top: 0; bottom: 0; inset-inline-start: 0;
      z-index: 50;
      transition: width 0.2s ease, transform 0.22s ease;
    }
    .app-shell.collapsed .sidebar { width: 74px; }
    .app-shell.collapsed .sb-text,
    .app-shell.collapsed .nav-group-label,
    .app-shell.collapsed .sb-brand-sub { display: none; }
    .app-shell.collapsed .nav-item { justify-content: center; padding: 10px; }
    .app-shell.collapsed .sb-brand { justify-content: center; padding: 14px 10px; }

    .sb-brand {
      height: var(--header-h);
      padding: 12px 18px;
      border-bottom: 1px solid var(--border);
      display: flex; align-items: center; gap: 11px;
      flex-shrink: 0;
    }
    .brand-mark {
      width: 38px; height: 38px; border-radius: 10px;
      background: var(--gold-pale); border: 1.5px solid var(--gold-light);
      color: var(--gold); display: flex; align-items: center; justify-content: center;
      flex-shrink: 0;
    }
    .sb-brand-title { font-size: 14.5px; font-weight: 700; color: var(--text-main); line-height: 1.2; }
    .sb-brand-sub { font-size: 11px; color: var(--gold-text); font-weight: 600; }

    .sb-nav {
      flex: 1;
      overflow-y: auto;
      padding: 12px 10px 20px;
    }
    .nav-group { margin-bottom: 8px; }
    .nav-group-label {
      font-size: 11px; font-weight: 700; color: var(--text-sec);
      padding: 2px 10px 4px; letter-spacing: 0.02em;
      display: flex; align-items: center; justify-content: space-between;
      cursor: pointer; user-select: none;
    }
    .nav-item {
      width: 100%;
      display: flex; align-items: center; gap: 10px;
      padding: 7px 12px;
      margin-bottom: 2px;
      border-radius: var(--r-sm);
      border: 1px solid transparent;
      background: transparent;
      color: var(--text-main);
      font-size: 13px; font-weight: 500; font-family: inherit;
      cursor: pointer; text-align: start;
      transition: background 0.14s ease, color 0.14s ease, border-color 0.14s ease;
    }
    .nav-item .ico { color: var(--text-sec); }
    .nav-item:hover { background: var(--bg-sec); }
    .nav-item:hover .ico { color: var(--text-main); }
    .nav-item.active {
      background: var(--gold-pale);
      border-color: var(--gold-light);
      color: var(--gold-text);
      font-weight: 700;
    }
    .nav-item.active .ico { color: var(--gold); }
    .nav-badge {
      margin-inline-start: auto;
      background: var(--gold); color: #FFFFFF;
      font-size: 10.5px; font-weight: 700;
      padding: 1px 7px; border-radius: 999px;
    }

    .sb-footer {
      padding: 12px 14px;
      border-top: 1px solid var(--border);
      background: var(--bg-main);
      font-size: 12px;
      color: var(--text-sec);
    }

    .sidebar-backdrop {
      position: fixed; inset: 0; background: rgba(37, 37, 37, 0.42);
      z-index: 45; display: none;
    }
    .sidebar-backdrop.open { display: block; }

    /* Main Column */
    .main-col {
      flex: 1;
      min-width: 0;
      margin-inline-start: var(--sidebar-w);
      display: flex; flex-direction: column;
      transition: margin 0.2s ease;
    }
    .app-shell.collapsed .main-col { margin-inline-start: 74px; }

    /* Minimal Top Header (64px) */
    .topbar {
      position: sticky; top: 0; z-index: 30;
      height: var(--header-h);
      background: rgba(255, 255, 255, 0.96);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--border);
      padding: 0 22px;
      display: flex; align-items: center; justify-content: space-between; gap: 14px;
    }
    .tb-start { display: flex; align-items: center; gap: 12px; min-width: 0; }
    .icon-btn {
      width: 38px; height: 38px; border-radius: var(--r-sm);
      border: 1px solid var(--border); background: var(--bg-main);
      color: var(--text-main); display: inline-flex; align-items: center; justify-content: center;
      cursor: pointer; transition: all 0.14s ease; flex-shrink: 0;
    }
    .icon-btn:hover { background: var(--gold-pale); border-color: var(--gold-light); color: var(--gold-text); }
    .crumb-wrap { min-width: 0; }
    .crumb-group { font-size: 11px; color: var(--text-sec); line-height: 1.1; }
    .crumb-title { font-size: 15.5px; font-weight: 700; color: var(--text-main); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    .tb-end { display: flex; align-items: center; gap: 10px; }
    .tb-search {
      display: flex; align-items: center; gap: 8px;
      background: var(--bg-sec); border: 1px solid var(--border);
      border-radius: 999px; padding: 4px 12px;
      width: 240px; transition: all 0.15s ease;
    }
    .tb-search:focus-within { background: var(--bg-main); border-color: var(--gold); box-shadow: 0 0 0 3px rgba(196, 146, 48, 0.14); }
    .tb-search .ico { color: var(--gold); }
    .tb-search input {
      border: none; background: transparent; padding: 4px 2px; min-height: 28px;
      font-size: 12.5px; box-shadow: none !important;
    }
    .user-chip {
      display: inline-flex; align-items: center; gap: 8px;
      padding: 5px 10px; border-radius: 999px;
      background: var(--bg-sec); border: 1px solid var(--border);
      font-size: 12px; color: var(--text-main); font-weight: 600;
    }

    /* Main Workspace Content */
    .workspace {
      width: 100%;
      max-width: 1380px;
      margin: 0 auto;
      padding: 22px 24px 48px;
    }

    /* Dedicated Page Views */
    .page-view { display: none; }
    .page-view.active { display: block; animation: fadeIn 0.16s ease; }
    @keyframes fadeIn { from { opacity: 0.4; transform: translateY(3px); } to { opacity: 1; transform: none; } }

    .page-head {
      display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between;
      gap: 12px; margin-bottom: 20px;
    }
    .page-head h1 { margin: 0 0 3px 0; font-size: 21px; font-weight: 700; color: var(--text-main); }
    .page-head p { margin: 0; font-size: 13px; color: var(--text-sec); }
    .page-actions { display: flex; flex-wrap: wrap; gap: 8px; }

    /* Sub-tabs inside complex modules (GL, Security) */
    .subtabs {
      display: flex; flex-wrap: wrap; gap: 6px;
      margin-bottom: 18px; padding-bottom: 10px;
      border-bottom: 1px solid var(--border);
    }
    .subtab {
      padding: 8px 14px; min-height: 36px;
      border-radius: var(--r-sm); border: 1px solid transparent;
      background: transparent; color: var(--text-sec);
      font-size: 13px; font-weight: 600; font-family: inherit;
      cursor: pointer; transition: all 0.14s ease;
    }
    .subtab:hover { background: var(--bg-main); color: var(--text-main); }
    .subtab.active {
      background: var(--gold-pale); border-color: var(--gold-light);
      color: var(--gold-text);
    }
    .subpanel { display: none; }
    .subpanel.active { display: block; }

    /* Buttons */
    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      background: var(--gold); color: #FFFFFF; font-weight: 600;
      border: 1.5px solid var(--gold); padding: 8px 15px; min-height: 38px;
      border-radius: var(--r-sm); cursor: pointer; font-size: 13px; font-family: inherit;
      transition: all 0.15s ease; text-decoration: none; white-space: nowrap;
    }
    .btn:hover { background: var(--gold-hover); border-color: var(--gold-hover); box-shadow: var(--shadow-gold); }
    .btn:disabled { opacity: 0.55; cursor: not-allowed; box-shadow: none; }
    .btn:focus-visible { outline: none; box-shadow: 0 0 0 3px rgba(196, 146, 48, 0.28); }
    .btn-sec { background: var(--bg-main); color: var(--gold-text); border: 1.5px solid var(--gold); box-shadow: none; }
    .btn-sec:hover { background: var(--gold-pale); color: var(--text-main); border-color: var(--gold-hover); box-shadow: none; }
    .btn-neutral { background: var(--bg-main); color: var(--text-main); border: 1px solid var(--border); box-shadow: none; }
    .btn-neutral:hover { background: var(--gold-pale); border-color: var(--gold-light); color: var(--gold-text); box-shadow: none; }
    .btn-sm { padding: 4px 10px; min-height: 30px; font-size: 12px; border-radius: 7px; }

    /* Cards, KPIs & Grids */
    .kpis {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(215px, 1fr));
      gap: 14px; margin-bottom: 20px;
    }
    .kpi {
      background: var(--bg-main); border: 1px solid var(--border);
      border-radius: var(--r-md); padding: 16px 18px;
      box-shadow: var(--shadow-xs);
      display: flex; flex-direction: column; gap: 8px;
      transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }
    .kpi:hover { border-color: var(--gold-light); box-shadow: var(--shadow-sm); }
    .kpi-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .kpi-ico {
      width: 34px; height: 34px; border-radius: 9px;
      background: var(--gold-pale); border: 1px solid var(--gold-light);
      color: var(--gold); display: flex; align-items: center; justify-content: center;
    }
    .kpi .l { font-size: 12.5px; font-weight: 500; color: var(--text-sec); }
    .kpi .v { font-size: 20px; font-weight: 700; color: var(--text-main); }

    .quick-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 12px; margin-bottom: 20px;
    }
    .quick-card {
      background: var(--bg-main); border: 1px solid var(--border);
      border-radius: var(--r-md); padding: 15px 16px;
      display: flex; align-items: center; gap: 12px;
      cursor: pointer; text-align: start; font-family: inherit;
      transition: all 0.15s ease;
    }
    .quick-card:hover { border-color: var(--gold); background: var(--gold-pale); box-shadow: var(--shadow-sm); }
    .quick-card strong { display: block; font-size: 13.5px; color: var(--text-main); }
    .quick-card span { font-size: 12px; color: var(--text-sec); }

    .g2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(380px, 100%), 1fr)); gap: 18px; margin-bottom: 18px; }
    .g-split { display: grid; grid-template-columns: minmax(320px, 420px) minmax(0, 1fr); gap: 18px; align-items: start; margin-bottom: 18px; }
    .r2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .r4 { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }

    .pnl {
      background: var(--bg-main); border: 1px solid var(--border);
      border-radius: var(--r-lg); padding: 20px 22px;
      margin-bottom: 18px; box-shadow: var(--shadow-xs);
      overflow-x: auto;
    }
    .g2 > .pnl, .g-split > .pnl { margin-bottom: 0; }
    .pnl h2 {
      margin: 0 0 14px 0; font-size: 15px; font-weight: 700; color: var(--text-main);
      border-bottom: 1px solid var(--border); padding-bottom: 10px;
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
    }
    .pnl-title-left { display: inline-flex; align-items: center; gap: 8px; }
    .sec-ico {
      width: 28px; height: 28px; border-radius: 8px;
      background: var(--gold-pale); border: 1px solid var(--gold-light);
      color: var(--gold); display: inline-flex; align-items: center; justify-content: center;
    }

    /* Forms */
    .fg { margin-bottom: 12px; }
    label { display: block; font-size: 12.5px; font-weight: 600; color: var(--text-main); margin-bottom: 5px; }
    input, select, textarea {
      width: 100%; padding: 8px 11px; min-height: 38px;
      border-radius: var(--r-sm); border: 1px solid var(--border);
      background: var(--bg-sec); color: var(--text-main);
      font-size: 13px; font-family: inherit;
      transition: border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
    }
    input:focus, select:focus, textarea:focus {
      outline: none; background: var(--bg-main);
      border-color: var(--gold); box-shadow: 0 0 0 3px rgba(196, 146, 48, 0.15);
    }
    input[type="checkbox"] { width: 16px; height: 16px; min-height: 16px; accent-color: var(--gold); vertical-align: middle; margin-inline-end: 6px; }

    /* Tables */
    .tbl-wrap { width: 100%; overflow-x: auto; }
    table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 12.8px; }
    th, td { padding: 10px 9px; text-align: start; border-bottom: 1px solid var(--border); vertical-align: middle; }
    thead th {
      background: var(--bg-sec); color: var(--text-sec); font-weight: 600; font-size: 12px;
      border-top: 1px solid var(--border); white-space: nowrap;
    }
    tbody tr:hover { background: var(--gold-pale); }
    tbody tr:last-child td { border-bottom: none; }
    td a { color: var(--gold-text); font-weight: 600; text-decoration: none; padding: 2px 5px; border-radius: 5px; }
    td a:hover { background: var(--gold-pale); text-decoration: underline; }

    /* Distinct Semantic Status Badges (Color + Text, Never Color Alone) */
    .ok, .warn, .no, .info-badge, .gold-badge {
      display: inline-flex; align-items: center; gap: 5px;
      padding: 3px 9px; border-radius: 999px;
      font-size: 11.5px; font-weight: 600; white-space: nowrap;
    }
    .ok { background: var(--ok-bg); color: var(--ok-text); border: 1px solid var(--ok-border); }
    .warn { background: var(--warn-bg); color: var(--warn-text); border: 1px solid var(--warn-border); }
    .no { background: var(--err-bg); color: var(--err-text); border: 1px solid var(--err-border); }
    .info-badge { background: var(--info-bg); color: var(--info-text); border: 1px solid var(--info-border); }
    .gold-badge { background: var(--gold-pale); color: var(--gold-text); border: 1px solid var(--gold-light); }

    /* Modal & Toast */
    #toast {
      position: fixed; bottom: 20px; left: 20px;
      background: var(--text-main); color: #FFFFFF;
      border: 1.5px solid var(--gold); padding: 12px 18px;
      border-radius: 12px; display: none; z-index: 120;
      font-size: 13px; max-width: min(460px, calc(100vw - 40px));
      box-shadow: 0 12px 28px rgba(37, 37, 37, 0.22);
    }
    #pay_modal {
      position: fixed; inset: 0; background: rgba(37, 37, 37, 0.45);
      backdrop-filter: blur(4px); display: flex; align-items: center; justify-content: center;
      z-index: 110; padding: 16px;
    }
    .modal-card {
      background: var(--bg-main); border: 1px solid var(--border);
      border-top: 4px solid var(--gold); border-radius: var(--r-lg);
      padding: 22px; width: min(620px, 95vw); max-height: 86vh; overflow: auto;
      box-shadow: 0 22px 48px rgba(37, 37, 37, 0.16);
    }

    /* Lightweight Top Progress Bar & Render Containment */
    #top_loader {
      position: fixed; top: 0; inset-inline: 0; height: 2.5px; z-index: 200;
      background: linear-gradient(90deg, var(--gold-light), var(--gold), var(--gold-hover));
      transform: scaleX(0); transform-origin: right; opacity: 0; pointer-events: none;
      transition: transform 0.25s ease, opacity 0.2s ease;
    }
    [dir="ltr"] #top_loader { transform-origin: left; }
    #top_loader.active { opacity: 1; transform: scaleX(0.78); }
    #top_loader.done { opacity: 0; transform: scaleX(1); }
    .pnl { content-visibility: auto; contain-intrinsic-size: auto 260px; }
    .page-view.active { animation: fadeInView 0.14s ease-out; }
    @keyframes fadeInView { from { opacity: 0.4; transform: translateY(3px); } to { opacity: 1; transform: none; } }

    /* Responsive Breakpoints (Tablet & Mobile) + LTR Support */
    [dir="ltr"] #toast { left: auto; right: 20px; }
    .lang-btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      min-height: 34px; padding: 4px 12px; border-radius: 999px;
      background: var(--gold-pale); border: 1px solid var(--gold-light);
      color: var(--gold-text); font-size: 12px; font-weight: 700; font-family: inherit;
      cursor: pointer; transition: all 0.14s ease; white-space: nowrap;
    }
    .lang-btn:hover { background: var(--gold); color: #FFFFFF; border-color: var(--gold); }
    @media (max-width: 1024px) {
      .sidebar { transform: translateX(100%); width: var(--sidebar-w) !important; }
      [dir="ltr"] .sidebar { transform: translateX(-100%); }
      .sidebar.mobile-open { transform: translateX(0); box-shadow: -8px 0 32px rgba(0, 0, 0, 0.15); }
      [dir="ltr"] .sidebar.mobile-open { transform: translateX(0); box-shadow: 8px 0 32px rgba(0, 0, 0, 0.15); }
      .main-col, .app-shell.collapsed .main-col { margin-inline-start: 0 !important; }
      .g-split { grid-template-columns: 1fr; }
      .tb-search { width: 170px; }
    }
    @media (max-width: 680px) {
      .topbar { padding: 0 12px; gap: 8px; }
      .workspace { padding: 14px 12px 40px; }
      .pnl { padding: 16px 14px; border-radius: var(--r-md); }
      .r2 { grid-template-columns: 1fr; }
      .tb-search, .user-chip { display: none; }
      .kpis { grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
      .kpi .v { font-size: 17.5px; }
      .page-head h1 { font-size: 18px; }
      th, td { padding: 8px 6px; font-size: 12px; }
    }
  </style>
</head>
<body>
  <div id="top_loader" aria-hidden="true"></div>
  <div id="toast" role="status" aria-live="polite"></div>

  <!-- Payment Details Modal -->
  <div id="pay_modal" class="hidden" onclick="if(event.target===this) closePayModal()">
    <div class="modal-card" role="dialog" aria-modal="true" aria-label="تفاصيل الدفعة">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid var(--border);">
        <h2 style="margin:0;font-size:16px;display:flex;align-items:center;gap:8px;">
          <span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18"/></svg></span>
          تفاصيل الدفعة والسند
        </h2>
        <button class="btn btn-sec btn-sm" onclick="closePayModal()">إغلاق</button>
      </div>
      <div id="pay_modal_body"></div>
    </div>
  </div>

  <!-- Login Stage -->
  <div id="login_stage" class="login-stage">
    <div id="login_box">
      <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:12px;">
        <div class="login-emblem">
          <svg class="ico ico-lg" viewBox="0 0 24 24"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>
        </div>
        <button type="button" id="login_lang_btn" class="lang-btn" onclick="toggleLang()" title="Switch Language">EN</button>
      </div>
      <h2>ARKANOS ENERGY OS</h2>
      <div class="login-sub">A Subsidiary of ARKANOS HOLDING · <span class="gold-badge">5.0-ENTERPRISE</span></div>
      <div class="fg"><label for="u_in">اسم المستخدم</label><input id="u_in" autocomplete="username" placeholder="أدخل اسم المستخدم" /></div>
      <div class="fg"><label for="p_in">كلمة المرور</label><input id="p_in" type="password" autocomplete="current-password" placeholder="أدخل كلمة المرور" onkeydown="if(event.key==='Enter') login()" /></div>
      <div class="fg"><label for="mfa_in">رمز التحقق الثنائي TOTP (عند التفعيل)</label><input id="mfa_in" inputmode="numeric" maxlength="6" placeholder="اختياري — 6 أرقام" onkeydown="if(event.key==='Enter') login()" /></div>
      <button id="btn_login" class="btn" style="width:100%;margin-top:6px;" onclick="login()">
        <svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><polyline points="10 17 15 12 10 7"/><line x1="15" y1="12" x2="3" y2="12"/></svg>
        <span id="btn_login_lbl">تسجيل الدخول</span>
      </button>
    </div>
  </div>

  <!-- Authenticated Enterprise App Shell (inert until login for instant first paint) -->
  <template id="app_tpl">
  <div id="app" class="app-shell hidden">
    <div id="sidebar_backdrop" class="sidebar-backdrop" onclick="toggleMobileSidebar(false)"></div>

    <!-- Collapsible Module Sidebar -->
    <aside id="sidebar" class="sidebar" aria-label="التنقل الرئيسي">
      <div class="sb-brand">
        <div class="brand-mark">
          <svg class="ico" viewBox="0 0 24 24"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>
        </div>
        <div class="sb-text">
          <div class="sb-brand-title">ARKANOS ENERGY</div>
          <div class="sb-brand-sub">5.0-ENTERPRISE</div>
        </div>
      </div>

      <nav class="sb-nav">
        <div class="nav-group" data-group="exec">
          <div class="nav-group-label">الإدارة التنفيذية</div>
          <button class="nav-item active" data-route="overview" onclick="navigate('overview')">
            <svg class="ico" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
            <span class="sb-text">نظرة عامة</span>
          </button>
        </div>

        <div class="nav-group" id="ng_commercial">
          <div class="nav-group-label">العمليات التجارية</div>
          <button class="nav-item" id="nav_deals" data-route="deals" onclick="navigate('deals')">
            <svg class="ico" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
            <span class="sb-text">الصفقات والعقود</span>
          </button>
          <button class="nav-item" id="nav_suppliers" data-route="suppliers" onclick="navigate('suppliers')">
            <svg class="ico" viewBox="0 0 24 24"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/></svg>
            <span class="sb-text">الموردون والعملاء</span>
          </button>
        </div>

        <div class="nav-group" id="ng_finance">
          <div class="nav-group-label">الإدارة المالية والمحاسبة</div>
          <button class="nav-item" id="nav_payments" data-route="payments" onclick="navigate('payments')">
            <svg class="ico" viewBox="0 0 24 24"><rect x="2" y="5" width="20" height="14" rx="2"/><line x1="2" y1="10" x2="22" y2="10"/></svg>
            <span class="sb-text">المدفوعات والسندات</span>
            <span id="nav_pending_badge" class="nav-badge hidden">0</span>
          </button>
          <button class="nav-item" id="nav_accounts" data-route="accounts" onclick="navigate('accounts')">
            <svg class="ico" viewBox="0 0 24 24"><path d="M3 21h18"/><path d="M5 21V7l7-4 7 4v14"/><path d="M9 21v-6h6v6"/></svg>
            <span class="sb-text">الحسابات البنكية</span>
          </button>
          <button class="nav-item" id="nav_receivables" data-route="receivables" onclick="navigate('receivables')">
            <svg class="ico" viewBox="0 0 24 24"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>
            <span class="sb-text">الذمم والتدفق النقدي</span>
          </button>
          <button class="nav-item" id="nav_gl" data-route="gl" onclick="navigate('gl')">
            <svg class="ico" viewBox="0 0 24 24"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>
            <span class="sb-text">الأستاذ العام والميزان</span>
          </button>
          <button class="nav-item" id="nav_fx" data-route="fx" onclick="navigate('fx')">
            <svg class="ico" viewBox="0 0 24 24"><polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>
            <span class="sb-text">الصرف وتحويل القابضة</span>
          </button>
        </div>

        <div class="nav-group" id="ng_logistics">
          <div class="nav-group-label">اللوجستيات والأسطول</div>
          <button class="nav-item" id="nav_trips" data-route="trips" onclick="navigate('trips')">
            <svg class="ico" viewBox="0 0 24 24"><circle cx="12" cy="10" r="3"/><path d="M12 21.7C17.3 17 20 13 20 10a8 8 0 1 0-16 0c0 3 2.7 7 8 11.7z"/></svg>
            <span class="sb-text">الرحلات والبوالص</span>
          </button>
          <button class="nav-item" id="nav_fleet" data-route="fleet" onclick="navigate('fleet')">
            <svg class="ico" viewBox="0 0 24 24"><rect x="1" y="3" width="15" height="13" rx="2"/><polygon points="16 8 20 8 23 11 23 16 16 16 16 8"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/></svg>
            <span class="sb-text">الأسطول والصيانة</span>
          </button>
        </div>

        <div class="nav-group">
          <div class="nav-group-label">الذكاء والأمان</div>
          <button class="nav-item" id="nav_intelligence" data-route="intelligence" onclick="navigate('intelligence')">
            <svg class="ico" viewBox="0 0 24 24"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>
            <span class="sb-text">السوق والذكاء التحليلي</span>
          </button>
          <button class="nav-item" id="nav_security" data-route="security" onclick="navigate('security')">
            <svg class="ico" viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
            <span class="sb-text">الأمان والإدارة</span>
          </button>
        </div>
      </nav>

      <div class="sb-footer">
        <div class="sb-text" id="role_badge" style="margin-bottom:8px;font-weight:600;color:var(--text-main);">—</div>
        <button class="btn btn-neutral btn-sm" style="width:100%;" onclick="logout()">
          <svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>
          <span class="sb-text">تسجيل الخروج</span>
        </button>
      </div>
    </aside>

    <!-- Main Content Column -->
    <div class="main-col">
      <!-- Uncluttered 64px Top Header -->
      <header class="topbar">
        <div class="tb-start">
          <button class="icon-btn" id="btn_sidebar_toggle" onclick="toggleSidebar()" aria-label="تبديل القائمة" title="القائمة">
            <svg class="ico" viewBox="0 0 24 24"><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/></svg>
          </button>
          <div class="crumb-wrap">
            <div class="crumb-group" id="crumb_group">الإدارة التنفيذية</div>
            <div class="crumb-title" id="crumb_title">نظرة عامة</div>
          </div>
        </div>

        <div class="tb-end">
          <div class="tb-search" role="search">
            <svg class="ico ico-sm" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input id="global_search" aria-label="بحث سريع بالسند / المرجع..." placeholder="بحث سريع بالسند / المرجع..." onkeydown="if(event.key==='Enter') quickSearchJump()" oninput="quickSearch(this.value)" />
          </div>
          <select id="display_cur" aria-label="عملة العرض" onchange="refresh()" style="width:auto;min-height:34px;padding:4px 10px;background:var(--bg-main);" title="عملة العرض">
            <option>USD</option><option>SAR</option><option>AED</option><option>SDG</option>
          </select>
          <button type="button" id="lang_toggle_btn" class="lang-btn" onclick="toggleLang()" title="Switch Language">EN</button>
        </div>
      </header>

      <main class="workspace">
        <div id="readonly_freeze_banner" class="hidden" style="background:#FFF8E6;border:1px solid #C49230;color:#7C5810;padding:12px 16px;border-radius:12px;margin-bottom:16px;display:flex;align-items:center;justify-content:space-between;gap:12px;font-weight:600;">
          <span>وضع الصيانة (القراءة فقط): تم إيقاف إدخال العمليات المالية مؤقتاً للحفاظ على سلامة البيانات، مع استمرار التقارير وتصدير CSV.</span>
          <span class="gold-badge">READ-ONLY FREEZE</span>
        </div>
        <!-- ==================== 1. EXECUTIVE OVERVIEW ==================== -->
        <section id="view_overview" class="page-view active">
          <div class="page-head">
            <div>
              <h1>لوحة القيادة التنفيذية</h1>
              <p>ملخص الأداء التشغيلي والمالي والتنبيهات النشطة حسب صلاحياتك.</p>
            </div>
            <div class="page-actions">
              <button class="btn btn-sec" id="ov_btn_pay" onclick="navigate('payments')">تسجيل دفعة</button>
              <button class="btn" id="ov_btn_deal" onclick="navigate('deals')">صفقة جديدة</button>
            </div>
          </div>

          <div class="kpis">
            <div class="kpi"><div class="kpi-top"><div class="l">صافي أرباح النقل</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/></svg></div></div><div class="v" id="k_profit">-</div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">هوامش الصفقات المؤهلة</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg></div></div><div class="v" id="k_comm">-</div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">الصفقات المؤهلة</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg></div></div><div class="v" id="k_qual">-</div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">شاحنات في الطريق</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><rect x="1" y="3" width="15" height="13" rx="2"/><polygon points="16 8 20 8 23 11 23 16 16 16 16 8"/></svg></div></div><div class="v" id="k_active">-</div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">رصيد احتياطي الصيانة</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg></div></div><div class="v" id="k_res">-</div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">المحول للقابضة</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M3 21h18"/><path d="M5 21V7l7-4 7 4v14"/></svg></div></div><div class="v" id="k_hold">-</div></div>
          </div>

          <div class="g2">
            <div class="pnl" id="pnl_alerts">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/></svg></span>التنبيهات والرقابة الفورية</span></h2>
              <div id="alerts_list"></div>
            </div>
            <div class="pnl">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg></span>أحدث النشاطات والوصول السريع</span></h2>
              <div id="ov_recent_activity" style="margin-bottom:14px;font-size:13px;"></div>
              <div class="quick-grid" style="margin-bottom:0;">
                <button class="quick-card" id="qc_payments" onclick="navigate('payments')">
                  <div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><rect x="2" y="5" width="20" height="14" rx="2"/><line x1="2" y1="10" x2="22" y2="10"/></svg></div>
                  <div><strong>المدفوعات والاعتمادات</strong><span id="qc_pay_sub">السندات والموافقات</span></div>
                </button>
                <button class="quick-card" id="qc_gl" onclick="navigate('gl')">
                  <div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg></div>
                  <div><strong>الأستاذ العام والميزان</strong><span>قيود القيد المزدوج</span></div>
                </button>
                <button class="quick-card" id="qc_trips" onclick="navigate('trips')">
                  <div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><rect x="1" y="3" width="15" height="13" rx="2"/><polygon points="16 8 20 8 23 11 23 16 16 16 16 8"/></svg></div>
                  <div><strong>الرحلات والأسطول</strong><span>التسليم وحساب الفاقد</span></div>
                </button>
              </div>
            </div>
          </div>
        </section>

        <!-- ==================== 2. DEALS & CONTRACTS ==================== -->
        <section id="view_deals" class="page-view">
          <div class="page-head">
            <div>
              <h1>الصفقات والعقود التجارية</h1>
              <p>تأهيل صفقات البواخر والصهاريج والبراميل ومتابعة مراحل الوثائق والتحصيل.</p>
            </div>
            <div class="page-actions">
              <button class="btn btn-sec" id="btn_deals_csv" onclick="dl('deals')">تصدير CSV الصفقات</button>
            </div>
          </div>

          <div class="g-split">
            <div class="pnl" id="pnl_deal">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg></span>تسجيل وتأهيل صفقة</span></h2>
              <div class="r2">
                <div class="fg"><label for="d_type">النوع</label><select id="d_type"><option value="B2C_TRUCK">صهاريج B2C</option><option value="B2C_DRUM">براميل/زيوت B2C</option><option value="B2B_VESSEL">باخرة B2B</option></select></div>
                <div class="fg"><label for="d_cli">العميل</label><input id="d_cli" placeholder="شركة تعدين / مستورد" /></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="d_prd">المنتج</label><input id="d_prd" value="Diesel EN590" /></div>
                <div class="fg"><label for="d_vol">الكمية</label><input id="d_vol" type="number" step="0.01" value="36000" /></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="d_prc">سعر الوحدة</label><input id="d_prc" type="number" step="0.01" value="0.95" /></div>
                <div class="fg"><label for="d_mrg">العمولة/الهامش للوحدة</label><input id="d_mrg" type="number" step="0.01" value="0.08" /></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="d_cur">العملة</label><select id="d_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
                <div class="fg"><label for="d_loc">التسليم</label><input id="d_loc" value="بورتسودان" /></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="d_pay">الدفع</label><select id="d_pay"><option value="CASH_ON_DELIVERY">نقدي/تحويل عند التسليم</option><option value="UAE_BANK">بنك الإمارات</option><option value="KSA_BANK">بنك السعودية</option><option value="LC">LC</option><option value="SBLC">SBLC</option><option value="UNVERIFIED">غير مؤكد</option></select></div>
                <div class="fg"><label for="d_due">تاريخ الاستحقاق (اختياري)</label><input id="d_due" type="date" /></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="d_sup">المورد (اختياري)</label><select id="d_sup"><option value="">بدون مورد</option></select></div>
                <div class="fg" style="display:flex;align-items:flex-end;padding-bottom:6px;"><label style="margin:0;cursor:pointer;"><input type="checkbox" id="d_ovr" /> تجاوز الحد الأدنى (CEO)</label></div>
              </div>
              <button class="btn" style="width:100%;" onclick="addDeal()">تسجيل الصفقة</button>
            </div>

            <div class="pnl" id="pnl_deals_tbl">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/></svg></span>سجل الصفقات</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>#</th><th>النوع</th><th>العميل</th><th>المنتج</th><th>الكمية</th><th>الهامش</th><th>الوثائق والتحصيل</th><th>الجدية</th><th>إجراءات</th></tr></thead><tbody id="tb_deals"></tbody></table></div>
            </div>
          </div>
        </section>

        <!-- ==================== 3. SUPPLIERS & LEADS ==================== -->
        <section id="view_suppliers" class="page-view">
          <div class="page-head">
            <div>
              <h1>الموردون وعملاء الواتساب</h1>
              <p>اعتماد الموردين الموثقين ومتابعة استفسارات وطلبات العملاء الواردة عبر الواتساب.</p>
            </div>
          </div>
          <div class="g-split">
            <div class="pnl" id="box_add_sup">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg></span>إضافة مورد جديد</span></h2>
              <div class="fg"><label for="sp_n">اسم المورد</label><input id="sp_n" placeholder="مورد معتمد" /></div>
              <div class="fg"><label for="sp_c">الدولة</label><input id="sp_c" placeholder="الإمارات / السعودية" /></div>
              <button class="btn" id="btn_add_sup" style="width:100%;" onclick="addSupplier()">حفظ المورد</button>
            </div>
            <div class="pnl" id="pnl_sup">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/></svg></span>دليل الموردين</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>#</th><th>الاسم</th><th>الدولة</th><th>الوسطاء</th><th>توثيق POP</th></tr></thead><tbody id="tb_sup"></tbody></table></div>
            </div>
          </div>
          <div class="pnl" id="pnl_leads">
            <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg></span>طلبات وعملاء الواتساب</span></h2>
            <div class="tbl-wrap"><table><thead><tr><th>الوقت</th><th>المرسل</th><th>التصنيف</th><th>الرسالة</th></tr></thead><tbody id="tb_leads"></tbody></table></div>
          </div>
        </section>

        <!-- ==================== 4. PAYMENTS & VOUCHERS ==================== -->
        <section id="view_payments" class="page-view">
          <div class="page-head">
            <div>
              <h1>المدفوعات، السندات والاعتمادات</h1>
              <p>إنشاء سندات القبض والصرف مع ترحيل تلقائي للأستاذ العام وفصل الصلاحيات.</p>
            </div>
            <div class="page-actions">
              <button class="btn btn-sec" id="btn_pay_csv" onclick="dlPayments()">تصدير CSV المدفوعات</button>
            </div>
          </div>

          <div class="pnl" id="pnl_pay_form">
            <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M12 2v20"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg></span>تسجيل دفعة (سند قبض / صرف)</span></h2>
            <div class="r4">
              <div class="fg"><label for="p_cat">التصنيف</label><select id="p_cat" onchange="syncPayCategory()"><option value="DEAL_RECEIPT">قبض صفقة (وارد)</option><option value="FREIGHT_RECEIPT">قبض نولون (وارد)</option><option value="SUPPLIER_PAYMENT">سداد مورد (صادر)</option><option value="FUEL">وقود (صادر)</option><option value="DRIVER_ALLOWANCE">نثريات سائق (صادر)</option><option value="MAINTENANCE">صيانة (صادر)</option><option value="SALARY">رواتب (صادر)</option><option value="OTHER_EXPENSE">مصروفات أخرى (صادر)</option></select></div>
              <div class="fg"><label for="p_amt">المبلغ</label><input id="p_amt" type="number" step="0.01" min="0.01" placeholder="0.00" /></div>
              <div class="fg"><label for="p_cur">العملة</label><select id="p_cur" onchange="fillAccounts()"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
              <div class="fg"><label for="p_method">طريقة الدفع</label><select id="p_method" onchange="fillAccounts()"><option value="CASH">نقدي</option><option value="BANK_TRANSFER">تحويل بنكي</option><option value="MOBILE_WALLET">محفظة إلكترونية</option><option value="CHEQUE">شيك</option><option value="LC">LC</option><option value="SBLC">SBLC</option></select></div>
            </div>
            <div class="r4">
              <div class="fg"><label>الحساب <small id="p_acct_info" style="color:var(--gold-text);font-weight:500;"></small></label><select id="p_acct" onchange="showAcctInfo()"></select></div>
              <div class="fg" id="fg_p_deal"><label for="p_deal">الصفقة المرتبطة</label><select id="p_deal"><option value="">—</option></select></div>
              <div class="fg" id="fg_p_trip"><label for="p_trip">الرحلة المرتبطة</label><select id="p_trip"><option value="">—</option></select></div>
              <div class="fg" id="fg_p_sup"><label for="p_sup">المورد المرتبط</label><select id="p_sup"><option value="">—</option></select></div>
              <div class="fg"><label for="p_cp">الطرف الآخر</label><input id="p_cp" placeholder="اسم الدافع/المستلم" /></div>
              <div class="fg"><label for="p_ref">رقم المرجع</label><input id="p_ref" placeholder="رقم العملية" /></div>
              <div class="fg"><label for="p_note">ملاحظات</label><input id="p_note" placeholder="تفاصيل اختيارية" /></div>
            </div>
            <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
              <div id="p_thresh_hint" style="font-size:12px;color:var(--text-sec);">الدفعات التي تتجاوز حد الاعتماد (للمحاسب) تنتظر موافقة المدير التنفيذي.</div>
              <button class="btn" onclick="addPayment()">حفظ الدفعة</button>
            </div>
          </div>

          <div class="pnl" id="pnl_pay_list">
            <h2>
              <span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/></svg></span>سجل المدفوعات <small id="pay_count_badge" style="color:var(--text-sec);font-weight:500;"></small></span>
            </h2>
            <div class="r4">
              <input id="f_q" placeholder="بحث بالسند / الطرف / المرجع" oninput="loadPaymentsFiltered()" />
              <select id="f_status" onchange="loadPaymentsFiltered()"><option value="">كل الحالات</option><option value="CONFIRMED">مؤكدة</option><option value="PENDING">بانتظار الاعتماد</option><option value="REJECTED">مرفوضة</option><option value="REVERSED">معكوسة</option></select>
              <select id="f_dir" onchange="loadPaymentsFiltered()"><option value="">وارد + صادر</option><option value="IN">وارد (قبض)</option><option value="OUT">صادر (صرف)</option></select>
              <select id="f_cat" onchange="loadPaymentsFiltered()"><option value="">كل التصنيفات</option><option value="DEAL_RECEIPT">قبض صفقة</option><option value="FREIGHT_RECEIPT">قبض نولون</option><option value="SUPPLIER_PAYMENT">سداد مورد</option><option value="FUEL">وقود</option><option value="DRIVER_ALLOWANCE">نثريات سائق</option><option value="MAINTENANCE">صيانة</option><option value="SALARY">رواتب</option><option value="OTHER_EXPENSE">مصروفات أخرى</option></select>
              <select id="f_cur" onchange="loadPaymentsFiltered()"><option value="">كل العملات</option><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select>
              <select id="f_acct" onchange="loadPaymentsFiltered()"><option value="">كل الحسابات</option></select>
              <input id="f_from" type="date" title="من تاريخ" onchange="loadPaymentsFiltered()" />
              <input id="f_to" type="date" title="إلى تاريخ" onchange="loadPaymentsFiltered()" />
            </div>
            <div class="tbl-wrap"><table><thead><tr><th>السند</th><th>الوقت</th><th>التصنيف</th><th>المبلغ</th><th>الطريقة / الحساب</th><th>الربط</th><th>المنشئ / الاعتماد</th><th>الحالة</th><th>إجراءات</th></tr></thead><tbody id="tb_pays"></tbody></table></div>
          </div>
        </section>

        <!-- ==================== 5. PAYMENT ACCOUNTS ==================== -->
        <section id="view_accounts" class="page-view">
          <div class="page-head">
            <div>
              <h1>الحسابات البنكية والخزائن</h1>
              <p>متابعة الأرصدة المؤكدة، الحجوزات المعلّقة، والأرصدة المتاحة لكل عملة.</p>
            </div>
          </div>
          <div class="g-split">
            <div class="pnl" id="pnl_acc_add">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg></span>إضافة حساب مالي (CEO)</span></h2>
              <div class="fg"><label for="acc_name">اسم الحساب</label><input id="acc_name" placeholder="بنك الخرطوم - الجاري" /></div>
              <div class="r2">
                <div class="fg"><label for="acc_type">النوع</label><select id="acc_type"><option value="CASH">خزينة نقدية</option><option value="BANK">حساب بنكي</option><option value="MOBILE_WALLET">محفظة إلكترونية</option><option value="LC_FACILITY">تسهيل LC</option></select></div>
                <div class="fg"><label for="acc_cur">العملة</label><select id="acc_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
              </div>
              <div class="fg"><label for="acc_bank">البنك / الجهة</label><input id="acc_bank" placeholder="اسم البنك" /></div>
              <div class="fg"><label for="acc_ref">آخر 4 أرقام من الحساب (لا تُدخل الرقم الكامل)</label><input id="acc_ref" maxlength="24" placeholder="مثال: 4321" /></div>
              <button class="btn" style="width:100%;" onclick="addAccount()">إضافة حساب</button>
            </div>
            <div class="pnl" id="pnl_accounts">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2"/><line x1="3" y1="10" x2="21" y2="10"/></svg></span>دليل الحسابات والأرصدة</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>الحساب / البنك</th><th>النوع</th><th>العملة</th><th>الرصيد المؤكد / المتاح</th><th>التاريخ</th><th>الحالة</th></tr></thead><tbody id="tb_accounts"></tbody></table></div>
            </div>
          </div>
          <div class="pnl" id="pnl_acct_transfer" style="margin-top:16px;">
            <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg></span>تحويل داخلي بين الحسابات (Treasury Transfer · CEO)</span></h2>
            <div class="r4">
              <div class="fg"><label for="tr_from">من حساب</label><select id="tr_from"></select></div>
              <div class="fg"><label for="tr_to">إلى حساب</label><select id="tr_to"></select></div>
              <div class="fg"><label for="tr_amt">المبلغ (بعملة الحساب المصدر)</label><input id="tr_amt" type="number" step="0.01" min="0.01" placeholder="0.00" /></div>
              <div class="fg"><label for="tr_memo">بيان التحويل</label><input id="tr_memo" placeholder="تغذية حساب / تحويل خزينة" /></div>
            </div>
            <button class="btn" onclick="executeAccountTransfer()">تنفيذ التحويل وترحيل القيد</button>
          </div>
        </section>

        <!-- ==================== 6. RECEIVABLES & CASH FLOW ==================== -->
        <section id="view_receivables" class="page-view">
          <div class="page-head">
            <div>
              <h1>الذمم المالية والتدفق النقدي</h1>
              <p>ملخص الأرصدة، أعمار الديون المستحقة، وكشوفات العملاء والتدفق النقدي الشهري.</p>
            </div>
          </div>
          <div class="kpis" id="fin_kpis"></div>
          <div class="g2" id="fin_reports">
            <div class="pnl">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg></span>ذمم العملاء (أعمار الديون)</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>الصفقة</th><th>العميل</th><th>المتبقي</th><th>الاستحقاق / العمر</th><th>كشف</th></tr></thead><tbody id="tb_recv"></tbody></table></div>
            </div>
            <div class="pnl">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg></span>التدفق النقدي الشهري</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>الشهر</th><th>العملة</th><th>وارد</th><th>صادر</th><th>الصافي</th></tr></thead><tbody id="tb_flow"></tbody></table></div>
            </div>
          </div>
        </section>

        <!-- ==================== 7. GENERAL LEDGER & ACCOUNTING ==================== -->
        <section id="view_gl" class="page-view">
          <div class="page-head">
            <div>
              <h1>الأستاذ العام والمحاسبة (القيد المزدوج)</h1>
              <p>دليل الحسابات، ميزان المراجعة متعدد العملات، القيود اليومية، إغلاق الفترات، ومطابقة البنوك.</p>
            </div>
            <div class="page-actions">
              <button class="btn btn-sec" onclick="loadGL()">تحديث الأستاذ العام</button>
            </div>
          </div>

          <div class="subtabs" role="tablist">
            <button class="subtab active" data-sub="gl_tb" onclick="switchSubtab('view_gl', 'gl_tb', this)">ميزان المراجعة والتدقيق</button>
            <button class="subtab" data-sub="gl_stmts" onclick="switchSubtab('view_gl', 'gl_stmts', this)">القوائم المالية (الدخل والميزانية)</button>
            <button class="subtab" data-sub="gl_coa" onclick="switchSubtab('view_gl', 'gl_coa', this)">دليل الحسابات والعملات</button>
            <button class="subtab" id="tab_gl_je" data-sub="gl_je" onclick="switchSubtab('view_gl', 'gl_je', this)">قيد يومي يدوي</button>
            <button class="subtab" data-sub="gl_periods" onclick="switchSubtab('view_gl', 'gl_periods', this)">الفترات المحاسبية</button>
            <button class="subtab" data-sub="gl_recon" onclick="switchSubtab('view_gl', 'gl_recon', this)">مطابقة كشف البنك</button>
          </div>

          <div id="gl_tb" class="subpanel active">
            <div class="kpis" id="gl_summary_kpis"></div>
            <div class="pnl">
              <h2><span class="pnl-title-left"><span class="sec-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/></svg></span>ميزان المراجعة (Trial Balance)</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>العملة</th><th>رقم الحساب</th><th>اسم الحساب</th><th>التصنيف</th><th>مدين</th><th>دائن</th><th>الرصيد الصافي</th><th>بالدولار الوظيفي (مدين / دائن)</th></tr></thead><tbody id="tb_gl_tb"></tbody></table></div>
            </div>
          </div>

          <div id="gl_stmts" class="subpanel">
            <div class="kpis" id="gl_stmt_kpis"></div>
            <div class="g2">
              <div class="pnl">
                <h2><span class="pnl-title-left">قائمة الدخل (Income Statement · USD)</span></h2>
                <div class="tbl-wrap"><table><thead><tr><th>الحساب</th><th>البند</th><th>الرصيد (USD)</th></tr></thead><tbody id="tb_gl_is"></tbody></table></div>
              </div>
              <div class="pnl">
                <h2><span class="pnl-title-left">الميزانية العمومية (Balance Sheet · USD)</span></h2>
                <div class="tbl-wrap"><table><thead><tr><th>التصنيف</th><th>الحساب</th><th>الرصيد (USD)</th></tr></thead><tbody id="tb_gl_bs"></tbody></table></div>
              </div>
            </div>
          </div>

          <div id="gl_coa" class="subpanel">
            <div class="g2">
              <div class="pnl">
                <h2><span class="pnl-title-left">دليل حسابات الأستاذ العام (COA)</span></h2>
                <div class="tbl-wrap"><table><thead><tr><th>الرمز</th><th>اسم الحساب</th><th>التصنيف</th><th>الطبيعة</th><th>الحالة</th></tr></thead><tbody id="tb_gl_coa"></tbody></table></div>
              </div>
              <div class="pnl">
                <h2><span class="pnl-title-left">سجل العملات ودقة الكسور العشرية</span></h2>
                <div class="tbl-wrap"><table><thead><tr><th>العملة</th><th>الخانات العشرية</th><th>سياسة التقريب</th><th>عملة وظيفية</th></tr></thead><tbody id="tb_gl_cur"></tbody></table></div>
              </div>
            </div>
          </div>

          <div id="gl_je" class="subpanel">
            <div class="pnl" style="max-width:740px;">
              <h2><span class="pnl-title-left">ترحيل قيد يومي متوازن (CEO)</span></h2>
              <div class="r2">
                <div class="fg"><label for="je_date">تاريخ القيد</label><input id="je_date" type="date" /></div>
                <div class="fg"><label for="je_cur">العملة</label><select id="je_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
              </div>
              <div class="fg"><label for="je_desc">البيان / الوصف</label><input id="je_desc" placeholder="قيد تسوية أو ضخ رأس مال" /></div>
              <div class="r2">
                <div class="fg"><label for="je_dr_acct">الحساب المدين (Debit)</label><select id="je_dr_acct"></select></div>
                <div class="fg"><label for="je_cr_acct">الحساب الدائن (Credit)</label><select id="je_cr_acct"></select></div>
              </div>
              <div class="fg"><label for="je_amt">المبلغ المتوازن</label><input id="je_amt" type="number" step="0.01" min="0.01" placeholder="0.00" /></div>
              <button class="btn" onclick="postManualJournal()">ترحيل القيد المحاسبي</button>
            </div>
          </div>

          <div id="gl_periods" class="subpanel">
            <div class="g-split">
              <div class="pnl" id="pnl_close_period">
                <h2><span class="pnl-title-left">إغلاق فترة محاسبية (CEO)</span></h2>
                <div class="fg"><label for="per_code">الفترة (YYYY-MM)</label><input id="per_code" placeholder="2026-12" /></div>
                <div class="fg"><label for="per_note">ملاحظة الإغلاق</label><input id="per_note" placeholder="إقفال شهري معتمد" /></div>
                <button class="btn" style="width:100%;" onclick="closePeriod()">إغلاق الفترة نهائياً</button>
              </div>
              <div class="pnl">
                <h2><span class="pnl-title-left">الفترات المحاسبية</span></h2>
                <div class="tbl-wrap"><table><thead><tr><th>الفترة</th><th>الحالة</th><th>أغلقت بواسطة</th><th>وقت الإغلاق</th><th>ملاحظة</th></tr></thead><tbody id="tb_gl_periods"></tbody></table></div>
              </div>
            </div>
          </div>

          <div id="gl_recon" class="subpanel">
            <div class="g-split">
              <div class="pnl">
                <h2><span class="pnl-title-left">تسجيل مطابقة كشف بنك</span></h2>
                <div class="fg"><label for="br_acct">الحساب المالي</label><select id="br_acct"></select></div>
                <div class="r2">
                  <div class="fg"><label for="br_date">تاريخ الكشف</label><input id="br_date" type="date" /></div>
                  <div class="fg"><label for="br_bal">الرصيد الختامي بكشف البنك</label><input id="br_bal" type="number" step="0.01" placeholder="0.00" /></div>
                </div>
                <button class="btn" style="width:100%;" onclick="runBankRecon()">تنفيذ المطابقة</button>
              </div>
              <div class="pnl">
                <h2><span class="pnl-title-left">سجل المطابقات البنكية</span></h2>
                <div class="tbl-wrap"><table><thead><tr><th>التاريخ</th><th>الحساب</th><th>كشف البنك</th><th>الرصيد الدفتري</th><th>الفرق</th><th>الحالة</th></tr></thead><tbody id="tb_gl_recon"></tbody></table></div>
              </div>
            </div>
          </div>
        </section>

        <!-- ==================== 8. FX RATES & HOLDING ==================== -->
        <section id="view_fx" class="page-view">
          <div class="page-head">
            <div>
              <h1>أسعار الصرف وتحويلات القابضة</h1>
              <p>إدارة أسعار الصرف الرسمية (مع لقطات تاريخية غير قابلة للتعديل) وتوزيعات رأس المال لـ ARKANOS HOLDING.</p>
            </div>
          </div>
          <div class="g2">
            <div class="pnl" id="pnl_fx">
              <h2><span class="pnl-title-left">تحديث أسعار الصرف (مقابل 1 USD)</span></h2>
              <div class="r2">
                <div class="fg"><label for="fx_cur">العملة</label><select id="fx_cur"><option>SDG</option><option>SAR</option><option>AED</option></select></div>
                <div class="fg"><label for="fx_val">السعر مقابل 1 USD</label><input id="fx_val" type="number" step="0.0001" placeholder="مثال: 3.75" /></div>
              </div>
              <button class="btn" style="width:100%;margin-bottom:14px;" onclick="setFx()">حفظ السعر وتوثيق اللقطة</button>
              <div class="tbl-wrap"><table><thead><tr><th>العملة</th><th>لكل 1 USD</th><th>آخر تحديث</th><th>بواسطة</th></tr></thead><tbody id="tb_fx"></tbody></table></div>
            </div>

            <div class="pnl" id="pnl_hold">
              <h2><span class="pnl-title-left">تحويل الأرباح إلى ARKANOS HOLDING</span></h2>
              <div class="r2">
                <div class="fg"><label for="h_amt">المبلغ</label><input id="h_amt" type="number" step="0.01" value="1000" /></div>
                <div class="fg"><label for="h_cur">العملة</label><select id="h_cur"><option>USD</option><option>SAR</option><option>AED</option></select></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="h_tgt">الوجهة</label><select id="h_tgt"><option value="GOLD_RESERVE">احتياطي ذهب</option><option value="WORKING_CAPITAL">رأس مال عامل</option><option value="EXPANSION">توسع</option></select></div>
                <div class="fg"><label for="h_not">ملاحظة</label><input id="h_not" placeholder="تسوية شهرية" /></div>
              </div>
              <button class="btn" style="width:100%;margin-bottom:14px;" onclick="addHoldingTransfer()">اعتماد التحويل للقابضة</button>
              <div class="tbl-wrap" id="pnl_transfers"><table><thead><tr><th>الوقت</th><th>المبلغ</th><th>الوجهة</th><th>ملاحظة</th></tr></thead><tbody id="tb_transfers"></tbody></table></div>
            </div>
          </div>
        </section>

        <!-- ==================== 9. TRIPS & WAYBILLS ==================== -->
        <section id="view_trips" class="page-view">
          <div class="page-head">
            <div>
              <h1>إدارة الرحلات والبوالص والفاقد</h1>
              <p>توجيه الشاحنات، حساب صافي الأرباح والاحتياطي، ومتابعة التسليم الفعلي ونسب الفاقد.</p>
            </div>
            <div class="page-actions">
              <button class="btn btn-sec" id="btn_trips_csv" onclick="dl('trips')">تصدير CSV الرحلات</button>
            </div>
          </div>
          <div class="g-split">
            <div class="pnl" id="pnl_trip">
              <h2><span class="pnl-title-left">تسجيل رحلة نقل جديدة</span></h2>
              <div class="r2">
                <div class="fg"><label for="t_plate">لوحة الشاحنة</label><input id="t_plate" placeholder="خ 4521" /></div>
                <div class="fg"><label for="t_driver">السائق</label><input id="t_driver" placeholder="اسم السائق" /></div>
              </div>
              <div class="fg"><label for="t_route">المسار</label><input id="t_route" placeholder="بورتسودان -> عطبرة" /></div>
              <div class="r2">
                <div class="fg"><label for="t_lit">اللترات المحمّلة</label><input id="t_lit" type="number" value="36000" /></div>
                <div class="fg"><label for="t_hrs">ساعات الرحلة</label><input id="t_hrs" type="number" step="0.5" value="18" /></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="t_cur">العملة</label><select id="t_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
                <div class="fg"><label for="t_rev">النولون</label><input id="t_rev" type="number" step="0.01" value="2500" /></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="t_fuel">تكلفة الوقود</label><input id="t_fuel" type="number" step="0.01" value="450" /></div>
                <div class="fg"><label for="t_alw">نثريات السائق</label><input id="t_alw" type="number" step="0.01" value="200" /></div>
              </div>
              <div class="fg"><label for="t_m">مخصص صيانة (فارغ = 25% تلقائي)</label><input id="t_m" type="number" step="0.01" placeholder="تلقائي 25%" /></div>
              <button class="btn" style="width:100%;" onclick="addTrip()">حفظ الرحلة</button>
            </div>

            <div class="pnl">
              <h2><span class="pnl-title-left">سجل الرحلات والفاقد</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>#</th><th>الشاحنة</th><th>السائق</th><th>المسار</th><th>محمّل</th><th>مُسلّم</th><th>الفاقد</th><th>صافي الربح</th><th>الحالة</th><th>إجراءات</th></tr></thead><tbody id="tb_trips"></tbody></table></div>
            </div>
          </div>
        </section>

        <!-- ==================== 10. FLEET & MAINTENANCE ==================== -->
        <section id="view_fleet" class="page-view">
          <div class="page-head">
            <div>
              <h1>الأسطول وجدول الصيانة</h1>
              <p>متابعة ساعات التشغيل، مواعيد تغيير الزيت، وتكاليف واحتياطيات الصيانة.</p>
            </div>
          </div>
          <div class="g2">
            <div class="pnl" id="pnl_fleet_sup">
              <div id="box_add_truck">
                <h2><span class="pnl-title-left">إضافة شاحنة للأسطول</span></h2>
                <div class="r2">
                  <div class="fg"><label for="tk_p">لوحة الشاحنة</label><input id="tk_p" placeholder="خ 9900" /></div>
                  <div class="fg"><label for="tk_i">دورة الزيت (ساعات)</label><input id="tk_i" type="number" value="200" /></div>
                </div>
                <button class="btn btn-sec" id="btn_add_truck" style="width:100%;" onclick="addTruck()">إضافة شاحنة</button>
              </div>
            </div>

            <div class="pnl" id="pnl_maint">
              <h2><span class="pnl-title-left">تسجيل عملية صيانة</span></h2>
              <div class="r2">
                <div class="fg"><label for="m_plate">لوحة الشاحنة</label><input id="m_plate" placeholder="خ 4521" /></div>
                <div class="fg"><label for="m_type">النوع</label><select id="m_type"><option value="OIL_CHANGE">تغيير زيت</option><option value="TIRES">إطارات</option><option value="BRAKES">فرامل</option><option value="ENGINE">محرك</option><option value="OTHER">أخرى</option></select></div>
              </div>
              <div class="r2">
                <div class="fg"><label for="m_cost">التكلفة</label><input id="m_cost" type="number" step="0.01" /></div>
                <div class="fg"><label for="m_cur">العملة</label><select id="m_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
              </div>
              <div class="fg"><label for="m_hrs">ساعات التشغيل عند الصيانة</label><input id="m_hrs" type="number" step="0.5" value="0" /></div>
              <button class="btn" style="width:100%;" onclick="addMaint()">حفظ الصيانة</button>
            </div>
          </div>

          <div class="pnl" id="pnl_trucks">
            <h2><span class="pnl-title-left">حالة الأسطول ومواعيد الصيانة</span></h2>
            <div class="tbl-wrap"><table><thead><tr><th>اللوحة</th><th>ساعات منذ الصيانة</th><th>الدورة</th><th>الحالة</th><th>الاحتياطي</th></tr></thead><tbody id="tb_trucks"></tbody></table></div>
          </div>
        </section>

        <!-- ==================== 11. MARKET INTELLIGENCE & AI ==================== -->
        <section id="view_intelligence" class="page-view">
          <div class="page-head">
            <div>
              <h1>استخبارات السوق والذكاء التحليلي</h1>
              <p>مراقبة حداثة وموثوقية مصادر البيانات الخارجية والاستعلام التحليلي المقيّد بالصلاحيات (للقراءة فقط).</p>
            </div>
          </div>
          <div class="g2" id="pnl_intel">
            <div class="pnl">
              <h2><span class="pnl-title-left">سجل مصادر البيانات الخارجية</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>المصدر</th><th>الفئة</th><th>الحالة</th><th>الحداثة</th><th>الموثوقية</th></tr></thead><tbody id="tb_sources"></tbody></table></div>
            </div>
            <div class="pnl">
              <h2><span class="pnl-title-left">المساعد التحليلي المقيّد بالصلاحيات (Read-Only AI)</span></h2>
              <p style="font-size:12.5px;color:var(--text-sec);margin-top:0;">يعمل بوضع القراءة فقط؛ يميّز بين الحقائق الموثّقة والتقارير الخارجية والمقيدة، ويحظر أوامر التعديل أو حقن الأوامر.</p>
              <div class="fg"><input id="ai_q" placeholder="مثال: ما هي أسعار الصرف الحالية أو أرصدة المدفوعات؟" onkeydown="if(event.key==='Enter') askAi()" /></div>
              <button class="btn" onclick="askAi()">تشغيل الاستعلام التحليلي</button>
              <div id="ai_out" style="margin-top:14px;"></div>
            </div>
          </div>
        </section>

        <!-- ==================== 12. SECURITY, USERS & ADMINISTRATION ==================== -->
        <section id="view_security" class="page-view">
          <div class="page-head">
            <div>
              <h1>الأمان، المستخدمون وإدارة النظام</h1>
              <p>حماية الحساب الشخصي (TOTP MFA)، إدارة المستخدمين والصلاحيات، سجل التدقيق الرقابي، ومراقبة صحة النظام.</p>
            </div>
            <div class="page-actions" id="sec_ceo_actions">
              <button class="btn btn-sec btn-sm" id="btn_verify" onclick="verifyAudit()">فحص سلامة السجل</button>
              <button class="btn btn-sec btn-sm" id="btn_checkpoint" onclick="createCheckpoint()">نقطة تحقق خارجية</button>
              <button class="btn btn-sec btn-sm" id="btn_backup" onclick="backup()">نسخة احتياطية</button>
              <button class="btn btn-neutral btn-sm" id="btn_audit_csv" onclick="dl('audit')">CSV التدقيق</button>
            </div>
          </div>

          <div class="subtabs" role="tablist">
            <button class="subtab active" data-sub="sec_personal" onclick="switchSubtab('view_security', 'sec_personal', this)">حسابي والمصادقة الثنائية (MFA)</button>
            <button class="subtab" id="tab_sec_users" data-sub="sec_users" onclick="switchSubtab('view_security', 'sec_users', this)">المستخدمون والصلاحيات</button>
            <button class="subtab" id="tab_sec_audit" data-sub="sec_audit" onclick="switchSubtab('view_security', 'sec_audit', this)">التدقيق ورصد الشذوذ</button>
            <button class="subtab" id="tab_sec_metrics" data-sub="sec_metrics" onclick="switchSubtab('view_security', 'sec_metrics', this)">صحة ومؤشرات النظام</button>
          </div>

          <div id="sec_personal" class="subpanel active">
            <div class="g2">
              <div class="pnl">
                <h2><span class="pnl-title-left">كلمة المرور والمصادقة الثنائية (TOTP MFA)</span></h2>
                <button class="btn btn-sec" style="margin-bottom:14px;" onclick="changePassword()">تغيير كلمة المرور</button>
                <div style="border-top:1px solid var(--border);padding-top:14px;">
                  <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
                    <button class="btn btn-sm" onclick="mfaSetup()">إعداد رمز TOTP جديد</button>
                    <button class="btn btn-sec btn-sm" onclick="mfaEnable()">تفعيل MFA</button>
                    <button class="btn btn-neutral btn-sm" onclick="mfaDisable()">تعطيل MFA</button>
                  </div>
                  <div class="fg"><label for="mfa_verify_in">رمز التحقق (6 أرقام من تطبيق المصادقة)</label><input id="mfa_verify_in" maxlength="6" placeholder="123456" /></div>
                  <div id="mfa_setup_out" style="font-size:12px;color:var(--text-sec);word-break:break-all;"></div>
                </div>
              </div>
              <div class="pnl">
                <h2><span class="pnl-title-left">صلاحيات دوري الحالية (RBAC Deny-by-Default)</span></h2>
                <div id="my_perms_list" style="display:flex;flex-wrap:wrap;gap:6px;"></div>
              </div>
            </div>
          </div>

          <div id="sec_users" class="subpanel">
            <div class="g-split">
              <div class="pnl">
                <h2><span class="pnl-title-left">إنشاء مستخدم جديد (CEO)</span></h2>
                <div class="fg"><label for="nu_name">اسم المستخدم</label><input id="nu_name" placeholder="username" /></div>
                <div class="fg"><label for="nu_pass">كلمة المرور (10 أحرف على الأقل)</label><input id="nu_pass" type="password" /></div>
                <div class="fg"><label for="nu_role">الدور</label><select id="nu_role"><option value="accountant">accountant</option><option value="broker">broker</option><option value="dispatcher">dispatcher</option><option value="holding_ceo">holding_ceo</option></select></div>
                <button class="btn" style="width:100%;" onclick="createUser()">إنشاء المستخدم</button>
              </div>
              <div class="pnl">
                <h2><span class="pnl-title-left">إدارة المستخدمين</span></h2>
                <div class="tbl-wrap"><table><thead><tr><th>#</th><th>المستخدم</th><th>الدور</th><th>الحالة</th><th>إجراءات</th></tr></thead><tbody id="tb_users"></tbody></table></div>
              </div>
            </div>
          </div>

          <div id="sec_audit" class="subpanel">
            <div class="pnl" id="pnl_anomalies">
              <h2><span class="pnl-title-left">رصد الشذوذ الأمني والاحتيال المالي</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>الوقت</th><th>القاعدة</th><th>الخطورة</th><th>الملخص</th><th>الحالة</th><th>إجراء</th></tr></thead><tbody id="tb_anomalies"></tbody></table></div>
            </div>
            <div class="pnl" id="pnl_audit">
              <h2><span class="pnl-title-left">سجل التدقيق الرقابي (Audit Trail)</span></h2>
              <div class="tbl-wrap"><table><thead><tr><th>الوقت</th><th>المستخدم</th><th>الإجراء</th><th>الكيان</th><th>التفاصيل</th></tr></thead><tbody id="tb_audit"></tbody></table></div>
            </div>
          </div>

          <div id="sec_metrics" class="subpanel">
            <div class="kpis" id="sys_metrics_kpis"></div>
            <div class="pnl">
              <h2><span class="pnl-title-left">أداء مسارات API الحية (P50 / P95 / P99 ms)</span><button class="btn btn-sec btn-sm" onclick="loadSystemMetrics()">تحديث</button></h2>
              <div class="tbl-wrap"><table><thead><tr><th>المسار</th><th>الطلبات</th><th>الأخطاء</th><th>P50 (ms)</th><th>P95 (ms)</th><th>P99 (ms)</th></tr></thead><tbody id="tb_metrics_routes"></tbody></table></div>
            </div>
          </div>
        </section>
      </main>
    </div>
  </div>
  </template>

  <script>
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const $ = (id) => document.getElementById(id);
    const show = (id, on) => { const el = $(id); if (el) el.classList.toggle('hidden', !on); };
    function mountAppShell() {
      if ($('app')) return;
      const tpl = $('app_tpl');
      if (tpl && tpl.content) {
        document.body.appendChild(tpl.content.cloneNode(true));
        tpl.remove();
        if (LANG === 'en') applyI18n($('app'));
      }
    }

    let RATES = {}, CUR_ROLE = '', DASH_DEALS = [], FIN = null, CURRENT_ROUTE = 'overview';
    const ROUTE_META = {
      overview:     ['الإدارة التنفيذية', 'نظرة عامة'],
      deals:        ['العمليات التجارية', 'الصفقات والعقود'],
      suppliers:    ['العمليات التجارية', 'الموردون وعملاء الواتساب'],
      payments:     ['الإدارة المالية والمحاسبة', 'المدفوعات والسندات'],
      accounts:     ['الإدارة المالية والمحاسبة', 'الحسابات البنكية والخزائن'],
      receivables:  ['الإدارة المالية والمحاسبة', 'الذمم والتدفق النقدي'],
      gl:           ['الإدارة المالية والمحاسبة', 'الأستاذ العام والميزان'],
      fx:           ['الإدارة المالية والمحاسبة', 'أسعار الصرف وتحويلات القابضة'],
      trips:        ['اللوجستيات والأسطول', 'الرحلات والبوالص'],
      fleet:        ['اللوجستيات والأسطول', 'الأسطول والصيانة'],
      intelligence: ['الذكاء والأمان', 'السوق والذكاء التحليلي'],
      security:     ['الذكاء والأمان', 'الأمان وإدارة النظام'],
    };

    const conv = (amt, cur, to) => (RATES[cur] && RATES[to]) ? amt / RATES[cur] * RATES[to] : null;
    const eq = (amt, cur, to) => { if (cur === to) return ''; const v = conv(Number(amt), cur, to); return v === null ? ' <small>(بلا سعر)</small>' : ` <small style="color:var(--text-sec);">≈ <span class="cur-chip">${v.toLocaleString(undefined, {maximumFractionDigits: 2})} ${to}</span></small>`; };
    __I18N_SCRIPT__
    const toast = (m) => { const e = $('toast'); e.innerText = translateText(String(m ?? '')); e.style.display = 'block'; setTimeout(() => e.style.display = 'none', 3800); };
    const genKey = () => (crypto && crypto.randomUUID) ? crypto.randomUUID() : ('k-' + Date.now() + '-' + Math.random().toString(36).slice(2));
    const BUSY_LOCKS = new Set();
    async function withBusy(lockKey, fn) {
      if (BUSY_LOCKS.has(lockKey)) { toast('العملية قيد التنفيذ بالفعل، يرجى الانتظار...'); return; }
      BUSY_LOCKS.add(lockKey);
      const btn = (typeof event !== 'undefined' && event && event.target && event.target.closest) ? event.target.closest('button') : null;
      if (btn) btn.disabled = true;
      try { return await fn(); } finally { BUSY_LOCKS.delete(lockKey); if (btn) btn.disabled = false; }
    }

    function toggleSidebar() {
      if (window.innerWidth <= 1024) {
        toggleMobileSidebar(!$('sidebar').classList.contains('mobile-open'));
      } else {
        $('app').classList.toggle('collapsed');
      }
    }
    function toggleMobileSidebar(open) {
      $('sidebar').classList.toggle('mobile-open', !!open);
      $('sidebar_backdrop').classList.toggle('open', !!open);
    }

    const _TAB_TS = { gl: 0, security: 0, intelligence: 0 };
    const _TAB_TTL_MS = 20000;
    function _tabFresh(key) { return (Date.now() - (_TAB_TS[key] || 0)) < _TAB_TTL_MS; }

    function navigate(route, pushHash = true, skipLazy = false) {
      if (!ROUTE_META[route]) route = 'overview';
      const navEl = document.querySelector(`.nav-item[data-route="${route}"]`);
      if (navEl && navEl.classList.contains('hidden')) route = 'overview';
      CURRENT_ROUTE = route;
      document.querySelectorAll('.page-view').forEach(p => p.classList.toggle('active', p.id === 'view_' + route));
      document.querySelectorAll('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.route === route));
      $('crumb_group').innerText = translateText(ROUTE_META[route][0]);
      $('crumb_title').innerText = translateText(ROUTE_META[route][1]);
      toggleMobileSidebar(false);
      if (pushHash && location.hash !== '#' + route) history.replaceState(null, '', '#' + route);
      if (!skipLazy) {
        if (route === 'gl' && !_tabFresh('gl')) loadGL();
        if (route === 'security' && !_tabFresh('security')) loadSecurityModule();
        if (route === 'intelligence' && !_tabFresh('intelligence')) loadEnterpriseIntel(CUR_ROLE === 'holding_ceo');
      }
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
    window.addEventListener('hashchange', () => { const h = location.hash.replace('#', ''); if (h) navigate(h, false); });

    function switchSubtab(viewId, panelId, btnEl) {
      const root = $(viewId);
      root.querySelectorAll('.subtab').forEach(t => t.classList.remove('active'));
      root.querySelectorAll('.subpanel').forEach(p => p.classList.remove('active'));
      if (btnEl) btnEl.classList.add('active');
      const target = $(panelId);
      if (target) target.classList.add('active');
      if (panelId === 'sec_metrics') loadSystemMetrics();
      if (panelId === 'sec_users') loadUsers();
    }

    function quickSearch(val) {
      if ($('f_q')) { $('f_q').value = val; if (CURRENT_ROUTE === 'payments') loadPaymentsFiltered(); }
    }
    function quickSearchJump() {
      if (CUR_ROLE === 'holding_ceo' || CUR_ROLE === 'accountant') {
        navigate('payments');
        loadPaymentsFiltered();
      }
    }

    let _INFLIGHT = 0;
    function _setLoader(delta) {
      _INFLIGHT = Math.max(0, _INFLIGHT + delta);
      const bar = $('top_loader');
      if (!bar) return;
      if (_INFLIGHT > 0) { bar.classList.remove('done'); bar.classList.add('active'); }
      else { bar.classList.remove('active'); bar.classList.add('done'); }
    }

    async function req(url, opts={}) {
      const { headers = {}, ...rest } = opts;
      _setLoader(1);
      try {
        const r = await fetch(url, { ...rest, headers: {'Content-Type':'application/json', 'X-Requested-With':'arkanos', ...headers} });
        if (r.headers.get('X-Arkanos-Read-Only') === 'true') show('readonly_freeze_banner', true);
        if (r.status === 401 && !url.includes('/auth/login')) {
          if ($('app')) $('app').classList.add('hidden');
          $('login_stage').classList.remove('hidden');
          throw new Error('انتهت الجلسة');
        }
        const d = await r.json();
        if (!r.ok) {
          const msg = Array.isArray(d.detail) ? 'بيانات غير صالحة: ' + d.detail.map(x => (x.loc||[]).slice(-1)[0]).join('، ') : d.detail;
          throw new Error(msg || 'خطأ');
        }
        return d;
      } finally {
        _setLoader(-1);
      }
    }

    let SSE_ALLOWED = true;
    let _HEALTH_SYNCED = false;
    async function syncReadOnlyState(force = false) {
      if (_HEALTH_SYNCED && !force) return;
      _HEALTH_SYNCED = true;
      try {
        const h = await fetch('/api/health').then(r => r.json());
        show('readonly_freeze_banner', Boolean(h && h.read_only_freeze));
        if (h && h.sse_streaming === false) {
          SSE_ALLOWED = false;
          if (SSE_SRC) { try { SSE_SRC.close(); } catch (_) {} SSE_SRC = null; }
        }
      } catch (_) { _HEALTH_SYNCED = false; }
    }

    async function login() {
      const btn = $('btn_login');
      const lbl = $('btn_login_lbl');
      if (btn && btn.disabled) return;
      if (btn) btn.disabled = true;
      if (lbl) lbl.innerText = t('جاري تسجيل الدخول...', 'Signing in...');
      try {
        const payload = { username: $('u_in').value, password: $('p_in').value };
        if ($('mfa_in').value.trim()) payload.totp_code = $('mfa_in').value.trim();
        const authRes = await req('/api/auth/login', { method:'POST', body: JSON.stringify(payload) });
        if (authRes && authRes.role) CUR_ROLE = authRes.role;
        $('p_in').value = ''; $('mfa_in').value = '';
        mountAppShell();
        $('login_stage').classList.add('hidden'); $('app').classList.remove('hidden');
        const initial = location.hash.replace('#', '') || 'overview';
        navigate(initial, false, true);
        await refresh();
      } catch (e) { toast(e.message); }
      finally {
        if (btn) btn.disabled = false;
        if (lbl) lbl.innerText = t('تسجيل الدخول', 'Sign In');
      }
    }
    async function logout() { await fetch('/api/auth/logout', { method:'POST', headers:{'X-Requested-With':'arkanos'} }); location.reload(); }
    async function backup() { try { const d = await req('/api/system/backup', { method:'POST' }); toast(d.message); } catch (e) { toast(e.message); } }
    function dl(type) { window.location.href = `/api/export/${type}.csv`; }
    function paymentFilterParams() {
      const p = new URLSearchParams();
      if ($('f_q').value.trim()) p.set('q', $('f_q').value.trim());
      if ($('f_status').value) p.set('status', $('f_status').value);
      if ($('f_dir').value) p.set('direction', $('f_dir').value);
      if ($('f_cat').value) p.set('category', $('f_cat').value);
      if ($('f_cur').value) p.set('currency', $('f_cur').value);
      if ($('f_acct').value) p.set('account_id', $('f_acct').value);
      if ($('f_from').value) p.set('date_from', $('f_from').value);
      if ($('f_to').value) p.set('date_to', $('f_to').value);
      return p.toString();
    }
    function dlPayments() { const qs = paymentFilterParams(); window.location.href = '/api/export/payments.csv' + (qs ? '?' + qs : ''); }

    async function refresh() {
      _TAB_TS.gl = 0; _TAB_TS.security = 0; _TAB_TS.intelligence = 0;
      const disp = $('display_cur').value;
      const prefetchFin = (CUR_ROLE === 'holding_ceo' || CUR_ROLE === 'accountant');
      const [d, prefetchedFin] = await Promise.all([
        req('/api/dashboard-data?display=' + disp),
        prefetchFin ? req('/api/finance?display=' + disp).catch(() => null) : Promise.resolve(null),
      ]);
      RATES = d.rates; DASH_DEALS = d.deals || [];
      const role = d.user.role; CUR_ROLE = role;
      const ceo = role === 'holding_ceo', broker = role === 'broker', ops = role === 'dispatcher', acc = role === 'accountant';

      const ROLE_NAMES = {
        holding_ceo: t('المدير التنفيذي', 'Executive Director'),
        accountant: t('المحاسب المالي', 'Financial Accountant'),
        broker: t('وسيط الصفقات', 'Commercial Broker'),
        dispatcher: t('مشرف العمليات والأسطول', 'Fleet Dispatcher'),
      };
      if ($('role_badge')) $('role_badge').innerText = ROLE_NAMES[role] || role;

      // Role-derived navigation visibility (backend enforces actual authorization)
      syncReadOnlyState();
      show('pnl_acct_transfer', ceo);
      show('ng_commercial', ceo || broker || acc);
      show('nav_deals', ceo || broker || acc);
      show('nav_suppliers', ceo || broker);
      show('ng_finance', ceo || acc);
      show('nav_payments', ceo || acc);
      show('nav_accounts', ceo || acc);
      show('nav_receivables', ceo || acc);
      show('nav_gl', ceo || acc);
      show('nav_fx', ceo);
      show('ng_logistics', ceo || ops);
      show('nav_trips', ceo || ops);
      show('nav_fleet', ceo || ops);

      show('ov_btn_pay', ceo || acc); show('ov_btn_deal', ceo || broker);
      show('qc_payments', ceo || acc); show('qc_gl', ceo || acc); show('qc_trips', ceo || ops);
      show('pnl_deal', ceo || broker); show('btn_deals_csv', ceo || broker);
      show('pnl_acc_add', ceo); show('btn_pay_csv', ceo || acc);
      show('tab_gl_je', ceo); show('pnl_close_period', ceo);
      show('sec_ceo_actions', ceo); show('tab_sec_users', ceo); show('tab_sec_audit', ceo); show('tab_sec_metrics', ceo);

      const fmt = (v) => v === null || v === undefined ? 'مقيد' : (typeof v === 'object' ? (Object.entries(v).map(([c, n]) => Number(n).toLocaleString() + ' ' + c).join(' · ') || '0') : Number(v).toLocaleString());
      const fmtK = (key) => {
        const v = d.kpis[key]; if (v === null || v === undefined) return 'مقيد';
        const t = d.kpis_total[key];
        const parts = Object.entries(v).map(([c, n]) => `<span class="cur-chip">${esc(Number(n).toLocaleString() + ' ' + c)}</span>`).join(' · ');
        const miss = t.missing.length ? ' · بلا سعر: ' + esc(t.missing.join(',')) : '';
        return `<span class="cur-chip">${esc(t.total.toLocaleString())} ${esc(t.currency)}</span><br><small style="color:var(--text-sec);font-size:11.5px;font-weight:400;">${parts || '0'}${miss}</small>`;
      };
      $('k_profit').innerHTML = fmtK('total_trip_profit');
      $('k_comm').innerHTML = fmtK('expected_commission');
      $('k_qual').innerText = fmt(d.kpis.qualified_deals);
      $('k_active').innerText = fmt(d.kpis.active_trucks);
      $('k_res').innerHTML = fmtK('reserve_balance');
      $('k_hold').innerHTML = fmtK('transferred_to_holding');

      // Concise Executive Overview Recent Activity
      const recentItems = [];
      (d.deals || []).slice(0, 3).forEach(x => recentItems.push(`صفقة #${x.id} — <strong>${esc(x.client_name)}</strong> (${esc(x.product)} · ${esc(x.docs_stage)})`));
      (d.trips || []).slice(0, 2).forEach(t => recentItems.push(`رحلة #${t.id} — <strong>${esc(t.truck_plate)}</strong> (${esc(t.route)} · ${esc(t.trip_status)})`));
      $('ov_recent_activity').innerHTML = recentItems.map(s => `<div style="padding:6px 0;border-bottom:1px solid var(--border);">${s}</div>`).join('') || '<span style="color:var(--text-sec);">لا توجد نشاطات حديثة بعد</span>';

      $('tb_trips').innerHTML = d.trips.map(t => {
        const lossCls = t.loss_pct > d.loss_tolerance_pct ? 'no' : 'ok';
        const delBtn = t.trip_status === 'IN_TRANSIT' && !broker && !acc
          ? `<button class="btn btn-sm" onclick="deliver(${Number(t.id)}, ${Number(t.loaded_liters)})">تسليم</button> <button class="btn btn-sec btn-sm" onclick="cancelTrip(${Number(t.id)})">إلغاء</button>` : '';
        const wb = (broker || acc) ? '' : `<a href="/api/docs/waybill/${Number(t.id)}?lang=${LANG}" target="_blank" rel="noopener">بوليصة</a>`;
        return `<tr><td>${esc(t.id)}</td><td><strong>${esc(t.truck_plate)}</strong></td><td>${esc(t.driver_name)}</td><td>${esc(t.route)}</td>
          <td>${esc(t.loaded_liters)}</td><td>${esc(t.delivered_liters ?? '-')}</td>
          <td><span class="${lossCls}">${esc(t.loss_liters)} (${esc(t.loss_pct)}%)</span></td>
          <td>${broker ? 'مقيد' : '<span class="cur-chip">' + esc(t.net_profit) + ' ' + esc(t.currency) + '</span>' + eq(t.net_profit, t.currency, disp)}</td>
          <td><span class="info-badge">${esc(t.trip_status)}</span></td><td>${delBtn} ${wb}</td></tr>`;
      }).join('') || '<tr><td colspan="10" style="color:var(--text-sec);text-align:center;">لا توجد رحلات</td></tr>';

      $('tb_deals').innerHTML = d.deals.map(x => {
        const b = x.is_qualified ? `<span class="ok">✓ ${esc(x.status)}</span>` : `<span class="no">! ${esc(x.status)}</span>`;
        const cancelled = x.docs_stage === 'CANCELLED';
        const act = (cancelled || acc)
          ? (acc && !cancelled ? `<button class="btn btn-sec btn-sm" onclick="payDeal(${Number(x.id)})">تحصيل دفعة</button>` : '-')
          : `<button class="btn btn-sec btn-sm" onclick="nextDoc(${Number(x.id)}, '${esc(x.docs_stage)}')">ترقية</button> <button class="btn btn-sec btn-sm" onclick="payDeal(${Number(x.id)})">دفعة</button> <button class="btn btn-neutral btn-sm" onclick="cancelDeal(${Number(x.id)})">إلغاء</button> <a href="/api/docs/fco/${Number(x.id)}?lang=${LANG}" target="_blank" rel="noopener">FCO</a>`;
        return `<tr><td>#${esc(x.id)}</td><td>${esc(x.deal_type)}</td><td><strong>${esc(x.client_name)}</strong></td><td>${esc(x.product)}</td>
          <td>${esc(x.volume)}</td><td><span class="cur-chip">${(x.volume * x.commission_or_margin).toFixed(2)} ${esc(x.currency)}</span>${eq(x.volume * x.commission_or_margin, x.currency, disp)}</td>
          <td>${esc(x.docs_stage)}<br><small style="color:var(--text-sec);">${esc(x.paid_amount)} ${esc(x.currency)} · ${esc(x.settlement_status)}${x.due_date ? ' · استحقاق ' + esc(x.due_date) : ''}</small></td><td>${b}</td><td>${act}</td></tr>`;
      }).join('') || '<tr><td colspan="9" style="color:var(--text-sec);text-align:center;">لا توجد صفقات</td></tr>';

      $('tb_audit').innerHTML = d.audit_logs.map(a =>
        `<tr><td>${esc(a.created_at)}</td><td><strong>${esc(a.actor)}</strong></td><td><span class="gold-badge">${esc(a.action)}</span></td><td>${esc(a.entity)}#${esc(a.entity_id)}</td><td style="color:var(--text-sec);">${esc(a.details_json)}</td></tr>`
      ).join('') || '<tr><td colspan="5" style="color:var(--text-sec);text-align:center;">لا يوجد سجل</td></tr>';

      $('tb_fx').innerHTML = d.rate_rows.map(r => `<tr><td><strong>${esc(r.currency)}</strong></td><td><span class="cur-chip">${esc(r.per_usd)}</span></td><td>${esc(r.updated_at)}</td><td>${esc(r.updated_by)}</td></tr>`).join('')
        + (d.rates.SDG ? '' : '<tr><td colspan="4"><span class="no">سعر الجنيه السوداني غير مضبوط؛ لن يدخل في الإجماليات</span></td></tr>');

      const prevSup = $('d_sup').value;
      $('d_sup').innerHTML = '<option value="">بدون مورد</option>' + d.suppliers.map(sp => `<option value="${Number(sp.id)}">${esc(sp.name)}</option>`).join('');
      $('d_sup').value = prevSup;

      $('tb_trucks').innerHTML = d.trucks.map(t =>
        `<tr><td><strong>${esc(t.plate_number)}</strong></td><td>${esc(t.hours_since_service)}</td><td>${esc(t.service_interval_hours)}</td>
         <td>${t.service_due ? '<span class="no">! مستحقة</span>' : '<span class="ok">✓ سليمة</span>'}</td><td>${esc(fmt(t.reserve_balance))}</td></tr>`
      ).join('') || '<tr><td colspan="5" style="color:var(--text-sec);text-align:center;">لا توجد شاحنات</td></tr>';

      $('tb_sup').innerHTML = d.suppliers.map(sp =>
        `<tr><td>#${esc(sp.id)}</td><td><strong>${esc(sp.name)}</strong></td><td>${esc(sp.country)}</td><td>${esc(sp.chain_hops)}</td><td>${sp.pop_verified ? '<span class="ok">✓ موثق</span>' : '<span class="warn">غير موثق</span>'}</td></tr>`
      ).join('') || '<tr><td colspan="5" style="color:var(--text-sec);text-align:center;">لا يوجد موردون</td></tr>';

      $('tb_leads').innerHTML = d.whatsapp_leads.map(l =>
        `<tr><td>${esc(l.created_at)}</td><td><strong>${esc(l.sender)}</strong></td><td><span class="info-badge">${esc(l.intent)}</span></td><td>${esc(String(l.message_body).slice(0, 90))}</td></tr>`
      ).join('') || '<tr><td colspan="4" style="color:var(--text-sec);text-align:center;">لا توجد رسائل</td></tr>';

      $('tb_transfers').innerHTML = d.holding_transfers.map(h =>
        `<tr><td>${esc(h.created_at)}</td><td><strong class="cur-chip">${esc(h.amount)} ${esc(h.currency)}</strong></td><td><span class="gold-badge">${esc(h.allocation_target)}</span></td><td>${esc(h.notes)}</td></tr>`
      ).join('') || '<tr><td colspan="4" style="color:var(--text-sec);text-align:center;">لا توجد تحويلات</td></tr>';

      loadAlerts();
      connectLiveEvents();
      if (ceo || acc) await refreshFinance(d, role, prefetchedFin);
      if (CURRENT_ROUTE === 'gl' && (ceo || acc)) loadGL();
      if (CURRENT_ROUTE === 'security') loadSecurityModule();
      if (CURRENT_ROUTE === 'intelligence') loadEnterpriseIntel(ceo);
    }

    const PAY_RECEIPTS = ['DEAL_RECEIPT', 'FREIGHT_RECEIPT'];
    const METHOD_ACCT = { CASH: ['CASH'], BANK_TRANSFER: ['BANK'], CHEQUE: ['BANK'], MOBILE_WALLET: ['MOBILE_WALLET'], LC: ['LC_FACILITY', 'BANK'], SBLC: ['LC_FACILITY', 'BANK'] };
    const CAT_AR = { DEAL_RECEIPT: 'قبض صفقة', FREIGHT_RECEIPT: 'قبض نولون', SUPPLIER_PAYMENT: 'سداد مورد', FUEL: 'وقود', DRIVER_ALLOWANCE: 'نثريات سائق', MAINTENANCE: 'صيانة', SALARY: 'رواتب', OTHER_EXPENSE: 'مصروفات أخرى' };
    const METHOD_AR = { CASH: 'نقدي', BANK_TRANSFER: 'تحويل بنكي', MOBILE_WALLET: 'محفظة إلكترونية', CHEQUE: 'شيك', LC: 'LC', SBLC: 'SBLC' };
    const STATUS_AR = { CONFIRMED: 'مؤكدة', PENDING: 'بانتظار الاعتماد', REJECTED: 'مرفوضة', REVERSED: 'معكوسة' };
    const ACCT_AR = { CASH: 'خزينة', BANK: 'بنك', MOBILE_WALLET: 'محفظة', LC_FACILITY: 'تسهيل LC' };

    async function loadAlerts() {
      try {
        const a = await req('/api/alerts');
        const cls = { high: 'no', medium: 'warn', info: 'info-badge' };
        $('alerts_list').innerHTML = a.alerts.map(x => `<div style="margin-bottom:8px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;"><span class="${cls[x.severity] || 'info-badge'}">${esc(x.type)}</span> <span>${esc(x.message)}</span></div>`).join('') || '<span class="ok">✓ لا توجد تنبيهات نشطة</span>';
      } catch (_) {}
    }

    function syncPayCategory() {
      const cat = $('p_cat').value;
      show('fg_p_deal', cat === 'DEAL_RECEIPT');
      show('fg_p_trip', cat === 'FREIGHT_RECEIPT');
      show('fg_p_sup', cat === 'SUPPLIER_PAYMENT');
      if (cat !== 'DEAL_RECEIPT') $('p_deal').value = '';
      if (cat !== 'FREIGHT_RECEIPT') $('p_trip').value = '';
      if (cat !== 'SUPPLIER_PAYMENT') $('p_sup').value = '';
    }
    function showAcctInfo() {
      if (!FIN) return;
      const a = FIN.accounts.find(x => x.id === parseInt($('p_acct').value));
      $('p_acct_info').innerText = a ? `— المتاح: ${Number(a.available_balance).toLocaleString()} ${a.currency}` : '';
    }
    function fillAccounts() {
      if (!FIN) return;
      const cur = $('p_cur').value, ok = METHOD_ACCT[$('p_method').value] || [];
      const list = FIN.accounts.filter(a => a.is_active && a.currency === cur && ok.includes(a.type));
      $('p_acct').innerHTML = list.map(a => `<option value="${Number(a.id)}">${esc(a.name)} (المتاح: ${esc(Number(a.available_balance).toLocaleString())})</option>`).join('') || '<option value="">لا يوجد حساب مناسب</option>';
      showAcctInfo();
    }

    function renderPaymentsTable(list) {
      const role = CUR_ROLE;
      $('tb_pays').innerHTML = list.map(p => {
        const st = p.status === 'CONFIRMED' ? 'ok' : (p.status === 'PENDING' ? 'warn' : 'no');
        let act = `<button class="btn btn-sec btn-sm" onclick="viewPay(${Number(p.id)})">عرض</button> <a href="/api/docs/voucher/${Number(p.id)}?lang=${LANG}" target="_blank" rel="noopener">سند</a>`;
        if (role === 'holding_ceo' && p.status === 'PENDING') act += ` <button class="btn btn-sm" onclick="approvePay(${Number(p.id)})">اعتماد</button> <button class="btn btn-neutral btn-sm" onclick="rejectPay(${Number(p.id)})">رفض</button>`;
        if (role === 'holding_ceo' && p.status === 'CONFIRMED' && !p.reversal_of) act += ` <button class="btn btn-neutral btn-sm" onclick="reversePay(${Number(p.id)})">عكس</button>`;
        const link = p.deal_id ? 'صفقة #' + p.deal_id : (p.trip_id ? 'رحلة #' + p.trip_id : (p.supplier_id ? 'مورد #' + p.supplier_id : '-'));
        const dir = p.direction === 'IN' ? '+' : '−';
        return `<tr><td><strong>${esc(p.voucher_no)}</strong></td><td>${esc(p.created_at)}</td><td>${esc(CAT_AR[p.category] || p.category)}</td><td><strong class="cur-chip">${dir} ${esc(p.amount)} ${esc(p.currency)}</strong></td>
          <td>${esc(METHOD_AR[p.method] || p.method)}<br><small style="color:var(--text-sec);">${esc(p.account_name)}</small></td><td>${esc(link)}</td>
          <td>${esc(p.created_by)}<br><small style="color:var(--text-sec);">${esc(p.approved_by || p.decided_by || '-')}</small></td>
          <td><span class="${st}">${esc(STATUS_AR[p.status] || p.status)}</span></td><td>${act}</td></tr>`;
      }).join('') || '<tr><td colspan="9" style="color:var(--text-sec);text-align:center;">لا توجد دفعات</td></tr>';
    }

    async function loadPaymentsFiltered() {
      try {
        const qs = paymentFilterParams();
        const r = await req('/api/payments' + (qs ? '?' + qs : ''));
        $('pay_count_badge').innerText = `(${r.payments.length} من ${r.total})`;
        renderPaymentsTable(r.payments);
      } catch (e) { toast(e.message); }
    }

    async function viewPay(id) {
      try {
        const p = await req(`/api/payments/${id}`);
        $('pay_modal_body').innerHTML = `<table>
          <tr><th>السند</th><td><strong>${esc(p.voucher_no)}</strong></td><th>الحالة</th><td><span class="gold-badge">${esc(STATUS_AR[p.status] || p.status)}</span></td></tr>
          <tr><th>الاتجاه / التصنيف</th><td>${esc(p.direction)} · ${esc(CAT_AR[p.category] || p.category)}</td><th>المبلغ</th><td><strong class="cur-chip">${esc(p.amount)} ${esc(p.currency)}</strong></td></tr>
          <tr><th>الطريقة</th><td>${esc(METHOD_AR[p.method] || p.method)}</td><th>الحساب</th><td>${esc(p.account_name)} ${esc(p.account_masked_ref || '')}</td></tr>
          <tr><th>الطرف الآخر</th><td>${esc(p.counterparty || '-')}</td><th>المرجع</th><td>${esc(p.reference || '-')}</td></tr>
          <tr><th>المنشئ</th><td>${esc(p.created_by)} (${esc(p.created_at)})</td><th>الاعتماد</th><td>${esc(p.approved_by || '-')} (${esc(p.approved_at || '-')})</td></tr>
          <tr><th>قرار الإدارة</th><td>${esc(p.decided_by || '-')}</td><th>ملاحظة القرار</th><td>${esc(p.decision_note || '-')}</td></tr>
          <tr><th>ملاحظات</th><td colspan="3">${esc(p.note || '-')}</td></tr>
          <tr><th>سعر الصرف المسجّل</th><td colspan="3">${esc(p.fx_rate_used || '-')} (${esc(p.fx_rate_source || '-')} · ${esc(p.fx_effective_at || '-')})</td></tr>
        </table>`;
        $('pay_modal').classList.remove('hidden');
      } catch (e) { toast(e.message); }
    }
    function closePayModal() { $('pay_modal').classList.add('hidden'); }

    async function refreshFinance(d, role, preloaded = null) {
      try {
        const f = preloaded || await req('/api/finance?display=' + $('display_cur').value);
        FIN = f;
        const mapHtml = (m) => Object.entries(m || {}).map(([c, n]) => `<span class="cur-chip">${esc(Number(n).toLocaleString() + ' ' + c)}</span>`).join(' · ') || '0';
        const miss = (t) => t.missing.length ? ' · بلا سعر: ' + esc(t.missing.join(',')) : '';
        $('p_thresh_hint').innerText = `الدفعات التي تتجاوز ${Number(f.approval_threshold_usd).toLocaleString()} USD (للمحاسب) تنتظر موافقة المدير التنفيذي.`;
        $('nav_pending_badge').innerText = f.pending_count;
        show('nav_pending_badge', f.pending_count > 0);
        $('qc_pay_sub').innerText = f.pending_count > 0 ? `${f.pending_count} دفعة بانتظار الاعتماد` : 'السندات والموافقات';

        $('fin_kpis').innerHTML = `
          <div class="kpi"><div class="kpi-top"><div class="l">إجمالي أرصدة الحسابات</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><rect x="2" y="5" width="20" height="14" rx="2"/><line x1="2" y1="10" x2="22" y2="10"/></svg></div></div><div class="v"><span class="cur-chip">${esc(f.balances_total.total.toLocaleString())} ${esc(f.display)}</span><br><small style="color:var(--text-sec);font-size:11.5px;font-weight:400;">${mapHtml(f.balances)}${miss(f.balances_total)}</small></div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">ذمم العملاء المستحقة</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg></div></div><div class="v"><span class="cur-chip">${esc(f.receivables_total.total.toLocaleString())} ${esc(f.display)}</span><br><small style="color:var(--text-sec);font-size:11.5px;font-weight:400;">${mapHtml(f.receivables_by_cur)}${miss(f.receivables_total)}</small></div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">إجمالي الوارد المؤكد</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/></svg></div></div><div class="v" style="font-size:15.5px;">${mapHtml(f.summary.confirmed_in)}</div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">إجمالي الصادر المؤكد</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><line x1="12" y1="5" x2="12" y2="19"/><polyline points="19 12 12 19 5 12"/></svg></div></div><div class="v" style="font-size:15.5px;">${mapHtml(f.summary.confirmed_out)}</div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">دفعات بانتظار الاعتماد</div><div class="kpi-ico"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M9 11l3 3L22 4"/></svg></div></div><div class="v">${esc(f.pending_count)}</div></div>`;

        const prevD = $('p_deal').value, prevT = $('p_trip').value, prevS = $('p_sup').value, prevFA = $('f_acct').value;
        $('p_deal').innerHTML = '<option value="">—</option>' + d.deals.filter(x => x.is_qualified && x.docs_stage !== 'CANCELLED').map(x => `<option value="${Number(x.id)}">#${Number(x.id)} ${esc(x.client_name)} (${esc(x.currency)})</option>`).join('');
        $('p_trip').innerHTML = '<option value="">—</option>' + d.trips.filter(x => x.trip_status !== 'CANCELLED').map(x => `<option value="${Number(x.id)}">#${Number(x.id)} ${esc(x.truck_plate)} (${esc(x.currency)})</option>`).join('');
        $('p_sup').innerHTML = '<option value="">—</option>' + d.suppliers.map(x => `<option value="${Number(x.id)}">${esc(x.name)}</option>`).join('');
        $('f_acct').innerHTML = '<option value="">كل الحسابات</option>' + f.accounts.map(a => `<option value="${Number(a.id)}">${esc(a.name)} (${esc(a.currency)})</option>`).join('');
        $('br_acct').innerHTML = f.accounts.map(a => `<option value="${Number(a.id)}">${esc(a.name)} (${esc(a.currency)})</option>`).join('');
        const activeAcctOpts = f.accounts.filter(a => a.is_active).map(a => `<option value="${Number(a.id)}">${esc(a.name)} (${esc(a.currency)} · متاح: ${esc(Number(a.available_balance).toLocaleString())})</option>`).join('');
        if ($('tr_from')) $('tr_from').innerHTML = activeAcctOpts;
        if ($('tr_to')) $('tr_to').innerHTML = activeAcctOpts;
        $('p_deal').value = prevD; $('p_trip').value = prevT; $('p_sup').value = prevS; $('f_acct').value = prevFA;
        syncPayCategory(); fillAccounts();

        $('tb_accounts').innerHTML = f.accounts.map(a => `<tr><td><strong>${esc(a.name)}</strong>${a.bank_name ? '<br><small style="color:var(--text-sec);">' + esc(a.bank_name) + '</small>' : ''}${a.masked_account_ref ? ' <small style="color:var(--gold-text);">' + esc(a.masked_account_ref) + '</small>' : ''}</td><td>${esc(ACCT_AR[a.type] || a.type)}</td><td><strong>${esc(a.currency)}</strong></td>
          <td><strong class="cur-chip">${esc(Number(a.balance).toLocaleString())}</strong><br><small style="color:var(--text-sec);">المتاح: <span class="cur-chip">${esc(Number(a.available_balance).toLocaleString())}</span></small></td>
          <td><small style="color:var(--text-sec);">${esc(a.created_at)}</small></td>
          <td>${a.is_active ? '<span class="ok">✓ مفعّل</span>' : '<span class="no">موقوف</span>'}${role === 'holding_ceo' ? ` <button class="btn btn-sec btn-sm" onclick="toggleAccount(${Number(a.id)})">تبديل</button>` : ''}</td></tr>`).join('');

        if (paymentFilterParams()) { loadPaymentsFiltered(); }
        else { $('pay_count_badge').innerText = `(${f.payments.length} من ${f.total_payments_count})`; renderPaymentsTable(f.payments); }

        $('tb_recv').innerHTML = f.receivables.map(r => `<tr><td>#${Number(r.deal_id)}</td><td><strong>${esc(r.client_name)}</strong></td><td><strong class="cur-chip">${esc(r.balance.toLocaleString())} ${esc(r.currency)}</strong></td>
          <td><span class="${r.overdue ? 'no' : 'ok'}">${esc(r.due_date)} · ${r.overdue ? 'متأخرة ' + esc(r.days_past_due) + ' يوم' : esc(r.age_days) + ' يوم'} (${esc(r.bucket)})</span></td>
          <td><a href="/api/docs/statement?client=${encodeURIComponent(r.client_name)}&lang=${LANG}" target="_blank" rel="noopener">كشف</a></td></tr>`).join('') || '<tr><td colspan="5" style="color:var(--text-sec);text-align:center;">لا توجد ذمم</td></tr>';

        $('tb_flow').innerHTML = f.cashflow.map(r => `<tr><td>${esc(r.month)}</td><td><strong>${esc(r.currency)}</strong></td><td><span class="cur-chip">${esc(r.in.toLocaleString())}</span></td><td><span class="cur-chip">${esc(r.out.toLocaleString())}</span></td><td><strong class="cur-chip">${esc(r.net.toLocaleString())}</strong></td></tr>`).join('') || '<tr><td colspan="5" style="color:var(--text-sec);text-align:center;">لا توجد حركة</td></tr>';
      } catch (e) { toast(e.message); }
    }

    /* ==================== GENERAL LEDGER MODULE ==================== */
    async function loadGL() {
      _TAB_TS.gl = Date.now();
      try {
        const [tb, coa, curReg, periods, recon, br, stmts] = await Promise.all([
          req('/api/gl/trial-balance'),
          req('/api/gl/accounts'),
          req('/api/gl/currencies'),
          req('/api/gl/periods'),
          req('/api/gl/reconciliation-report'),
          req('/api/gl/reconciliations'),
          req('/api/gl/financial-statements'),
        ]);
        $('gl_summary_kpis').innerHTML = `
          <div class="kpi"><div class="kpi-top"><div class="l">توازن ميزان المراجعة</div></div><div class="v">${tb.all_balanced ? '<span class="ok">✓ متوازن 100%</span>' : '<span class="no">! غير متوازن</span>'}</div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">الإجمالي الوظيفي (USD)</div></div><div class="v"><span class="cur-chip">${esc(Number(tb.functional_total_debit_usd).toLocaleString())} USD</span></div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">مطابقة الدفعات مع الأستاذ العام</div></div><div class="v">${recon.ok ? '<span class="ok">✓ ' + esc(recon.payments_checked) + ' قيد مطابق</span>' : '<span class="no">! ' + esc(recon.total_discrepancies) + ' فروقات</span>'}</div></div>`;

        if (stmts && $('gl_stmt_kpis')) {
          const inc = stmts.income_statement || {};
          const bs = stmts.balance_sheet || {};
          $('gl_stmt_kpis').innerHTML = `
            <div class="kpi"><div class="kpi-top"><div class="l">إجمالي الإيرادات (USD)</div></div><div class="v"><span class="cur-chip">${esc(Number(inc.total_revenue_usd || 0).toLocaleString())} USD</span></div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">إجمالي المصروفات (USD)</div></div><div class="v"><span class="cur-chip">${esc(Number(inc.total_expense_usd || 0).toLocaleString())} USD</span></div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">صافي الدخل (Net Income)</div></div><div class="v"><strong class="cur-chip">${esc(Number(inc.net_income_usd || 0).toLocaleString())} USD</strong></div></div>
            <div class="kpi"><div class="kpi-top"><div class="l">معادلة الميزانية (الأصول = الخصوم + الملكية)</div></div><div class="v">${bs.accounting_equation_balanced ? '<span class="ok">✓ متطابقة 100%</span>' : '<span class="no">! غير متطابقة</span>'}</div></div>`;
          const isRows = [
            ...(inc.revenues || []).map(x => `<tr><td><span class="ok">إيراد</span> ${esc(x.account_code)}</td><td>${esc(x.name)}</td><td><span class="cur-chip">${esc(x.balance_str)}</span></td></tr>`),
            ...(inc.expenses || []).map(x => `<tr><td><span class="warn">مصروف</span> ${esc(x.account_code)}</td><td>${esc(x.name)}</td><td><span class="cur-chip">− ${esc(x.balance_str)}</span></td></tr>`),
          ];
          $('tb_gl_is').innerHTML = isRows.join('') || '<tr><td colspan="3" style="color:var(--text-sec);text-align:center;">لا توجد إيرادات أو مصروفات مرحّلة بعد</td></tr>';
          const bsRows = [
            ...(bs.assets || []).map(x => `<tr><td><span class="info-badge">أصول</span></td><td>${esc(x.account_code)} — ${esc(x.name)}</td><td><span class="cur-chip">${esc(x.balance_str)}</span></td></tr>`),
            ...(bs.liabilities || []).map(x => `<tr><td><span class="warn">خصوم</span></td><td>${esc(x.account_code)} — ${esc(x.name)}</td><td><span class="cur-chip">${esc(x.balance_str)}</span></td></tr>`),
            ...(bs.equity || []).map(x => `<tr><td><span class="gold-badge">ملكية</span></td><td>${esc(x.account_code)} — ${esc(x.name)}</td><td><span class="cur-chip">${esc(x.balance_str)}</span></td></tr>`),
          ];
          $('tb_gl_bs').innerHTML = bsRows.join('') || '<tr><td colspan="3" style="color:var(--text-sec);text-align:center;">لا توجد أرصدة ميزانية مرحّلة بعد</td></tr>';
        }

        const tbRows = [];
        (tb.trial_balances || []).forEach(b => {
          (b.accounts || []).forEach(a => {
            tbRows.push(`<tr><td><strong>${esc(b.currency)}</strong></td><td><span class="gold-badge">${esc(a.account_code)}</span></td><td>${esc(a.name)}</td><td>${esc(a.classification)}</td><td><span class="cur-chip">${esc(a.debit.toLocaleString())}</span></td><td><span class="cur-chip">${esc(a.credit.toLocaleString())}</span></td><td><strong class="cur-chip">${esc(a.net_balance.toLocaleString())}</strong></td><td><small class="cur-chip">${esc(a.func_debit_usd)} / ${esc(a.func_credit_usd)}</small></td></tr>`);
          });
        });
        $('tb_gl_tb').innerHTML = tbRows.join('') || '<tr><td colspan="8" style="color:var(--text-sec);text-align:center;">لا توجد قيود مرحّلة بعد</td></tr>';

        $('tb_gl_coa').innerHTML = coa.accounts.map(a => `<tr><td><strong>${esc(a.code)}</strong></td><td>${esc(a.name)}</td><td><span class="info-badge">${esc(a.classification)}</span></td><td>${esc(a.normal_side)}</td><td>${a.is_active ? '<span class="ok">✓ نشط</span>' : '<span class="no">موقوف</span>'}</td></tr>`).join('');
        const opts = coa.accounts.filter(a => a.is_active).map(a => `<option value="${esc(a.code)}">${esc(a.code)} — ${esc(a.name)}</option>`).join('');
        $('je_dr_acct').innerHTML = opts; $('je_cr_acct').innerHTML = opts;
        if (!$('je_date').value) $('je_date').value = new Date().toISOString().slice(0, 10);
        if (!$('br_date').value) $('br_date').value = new Date().toISOString().slice(0, 10);

        $('tb_gl_cur').innerHTML = curReg.currencies.map(c => `<tr><td><strong>${esc(c.code)}</strong></td><td>${esc(c.minor_units)}</td><td>${esc(c.rounding)}</td><td>${c.functional_eligible ? '<span class="gold-badge">مؤهلة</span>' : '—'}</td></tr>`).join('');
        $('tb_gl_periods').innerHTML = periods.periods.map(p => `<tr><td><strong>${esc(p.period)}</strong></td><td>${p.status === 'CLOSED' ? '<span class="no">مغلقة</span>' : '<span class="ok">✓ مفتوحة</span>'}</td><td>${esc(p.closed_by || '-')}</td><td>${esc(p.closed_at_utc || '-')}</td><td>${esc(p.close_note || '-')}</td></tr>`).join('') || '<tr><td colspan="5" style="color:var(--text-sec);text-align:center;">لا توجد فترات مسجّلة</td></tr>';
        $('tb_gl_recon').innerHTML = br.reconciliations.map(r => `<tr><td>${esc(r.statement_date)}</td><td>#${esc(r.payment_account_id)} (${esc(r.currency)})</td><td><span class="cur-chip">${esc((r.statement_closing_minor/100).toLocaleString())}</span></td><td><span class="cur-chip">${esc((r.book_closing_minor/100).toLocaleString())}</span></td><td><strong class="cur-chip">${esc((r.discrepancy_minor/100).toLocaleString())}</strong></td><td>${r.status === 'BALANCED' ? '<span class="ok">✓ متطابق</span>' : '<span class="no">! فرق</span>'}</td></tr>`).join('') || '<tr><td colspan="6" style="color:var(--text-sec);text-align:center;">لا توجد مطابقات بنكية بعد</td></tr>';
      } catch (e) { toast(e.message); }
    }

    async function postManualJournal() {
      return withBusy('gl_je', async () => {
        const amt = parseFloat($('je_amt').value);
        if (isNaN(amt) || amt <= 0) { toast('أدخل مبلغاً موجباً'); return; }
        try {
          const r = await req('/api/gl/journal', { method: 'POST', body: JSON.stringify({
            entry_date: $('je_date').value, currency: $('je_cur').value, description: $('je_desc').value,
            lines: [
              { account_code: $('je_dr_acct').value, debit: amt, credit: 0 },
              { account_code: $('je_cr_acct').value, debit: 0, credit: amt },
            ],
          })});
          toast(`تم ترحيل القيد ${r.entry_no} بنجاح`); $('je_amt').value = ''; $('je_desc').value = ''; loadGL();
        } catch (e) { toast(e.message); }
      });
    }
    async function closePeriod() {
      const code = $('per_code').value.trim();
      if (!confirm(translateText(`تأكيد إغلاق الفترة المحاسبية ${code}؟ لن يُسمح بالترحيل إليها لاحقاً.`))) return;
      try { const r = await req(`/api/gl/periods/${encodeURIComponent(code)}/close`, { method: 'POST', body: JSON.stringify({ note: $('per_note').value }) }); toast(r.message); loadGL(); } catch (e) { toast(e.message); }
    }
    async function runBankRecon() {
      try {
        const r = await req('/api/gl/reconciliations', { method: 'POST', body: JSON.stringify({
          payment_account_id: parseInt($('br_acct').value), statement_date: $('br_date').value,
          statement_closing_balance: parseFloat($('br_bal').value), lines: [],
        })});
        toast(`نتيجة المطابقة: ${r.status} | الفرق: ${r.discrepancy} ${r.currency}`); loadGL();
      } catch (e) { toast(e.message); }
    }

    /* ==================== SECURITY & ADMIN MODULE ==================== */
    async function loadSecurityModule() {
      _TAB_TS.security = Date.now();
      const tasks = [
        req('/api/security/permissions').then(pm => {
          $('my_perms_list').innerHTML = (pm.current_permissions || []).map(p => `<span class="gold-badge">${esc(p)}</span>`).join('');
        }).catch(() => {}),
      ];
      if (CUR_ROLE === 'holding_ceo') {
        tasks.push(loadUsers(), loadSystemMetrics());
      }
      await Promise.all(tasks);
    }
    async function loadUsers() {
      try {
        const r = await req('/api/users');
        $('tb_users').innerHTML = r.users.map(u => `<tr><td>#${esc(u.id)}</td><td><strong>${esc(u.username)}</strong></td><td><select style="min-height:30px;padding:2px 6px;width:auto;" onchange="changeUserRole(${Number(u.id)}, this.value)">${['holding_ceo','accountant','broker','dispatcher'].map(rl => `<option value="${rl}" ${u.role===rl?'selected':''}>${rl}</option>`).join('')}</select></td><td>${u.is_active ? '<span class="ok">✓ نشط</span>' : '<span class="no">موقوف</span>'}</td><td><button class="btn btn-sec btn-sm" onclick="toggleUser(${Number(u.id)})">تبديل الحالة</button></td></tr>`).join('');
      } catch (_) {}
    }
    async function createUser() {
      try {
        await req('/api/users', { method: 'POST', body: JSON.stringify({ username: $('nu_name').value, password: $('nu_pass').value, role: $('nu_role').value }) });
        toast('تم إنشاء المستخدم'); $('nu_name').value = ''; $('nu_pass').value = ''; loadUsers();
      } catch (e) { toast(e.message); }
    }
    async function toggleUser(uid) { try { await req(`/api/users/${uid}/toggle`, { method: 'POST' }); toast('تم تحديث حالة المستخدم وإلغاء جلساته النشطة'); loadUsers(); } catch (e) { toast(e.message); } }
    async function changeUserRole(uid, role) { try { const r = await req(`/api/users/${uid}/role`, { method: 'POST', body: JSON.stringify({ role }) }); toast(r.message); loadUsers(); } catch (e) { toast(e.message); loadUsers(); } }
    async function resolveAnomaly(aid, status) { const note = prompt(t('ملاحظة الإجراء الرقابي:'), status) ?? ''; try { const r = await req(`/api/security/anomalies/${aid}/status`, { method: 'POST', body: JSON.stringify({ status, note }) }); toast(r.message); loadEnterpriseIntel(true); } catch (e) { toast(e.message); } }
    async function executeAccountTransfer() {
      const fromId = parseInt($('tr_from').value), toId = parseInt($('tr_to').value), amt = $('tr_amt').value;
      if (isNaN(fromId) || isNaN(toId) || fromId === toId) { toast('اختر حسابين مختلفين للتحويل'); return; }
      if (!confirm(t('تأكيد تنفيذ التحويل الداخلي وترحيل القيد في الأستاذ العام؟'))) return;
      return withBusy('acct_transfer', async () => {
        try {
          const r = await req('/api/accounts/transfer', { method: 'POST', headers: {'Idempotency-Key': genKey()}, body: JSON.stringify({ from_account_id: fromId, to_account_id: toId, amount: amt, memo: $('tr_memo').value }) });
          toast(`تم التحويل ${r.transfer_ref} بنجاح`); $('tr_amt').value = ''; $('tr_memo').value = ''; refresh();
        } catch (e) { toast(e.message); }
      });
    }
    async function mfaSetup() { try { const r = await req('/api/auth/mfa/setup', { method: 'POST' }); $('mfa_setup_out').innerHTML = `<strong>المفتاح السري:</strong> <code>${esc(r.secret)}</code><br><small>${esc(r.provisioning_uri)}</small>`; toast(r.message); } catch (e) { toast(e.message); } }
    async function mfaEnable() { try { const r = await req('/api/auth/mfa/enable', { method: 'POST', body: JSON.stringify({ totp_code: $('mfa_verify_in').value }) }); toast(r.message); } catch (e) { toast(e.message); } }
    async function mfaDisable() { try { const r = await req('/api/auth/mfa/disable', { method: 'POST', body: JSON.stringify({ totp_code: $('mfa_verify_in').value }) }); toast(r.message); } catch (e) { toast(e.message); } }

    async function loadSystemMetrics() {
      if (CUR_ROLE !== 'holding_ceo') return;
      try {
        const m = await req('/api/metrics');
        $('sys_metrics_kpis').innerHTML = `
          <div class="kpi"><div class="kpi-top"><div class="l">زمن استجابة القاعدة</div></div><div class="v"><span class="cur-chip">${esc(m.db_ping_ms)} ms</span></div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">الجلسات النشطة / SSE</div></div><div class="v">${esc(m.active_sessions)} / ${esc(m.sse_active_connections)}</div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">استهلاك الذاكرة (RSS)</div></div><div class="v"><span class="cur-chip">${esc(m.process_rss_mb ?? '-')} MB</span></div></div>
          <div class="kpi"><div class="kpi-top"><div class="l">سلامة الأستاذ العام</div></div><div class="v">${m.gl_reconciled ? '<span class="ok">✓ سليم</span>' : '<span class="no">! ' + esc(m.gl_discrepancies_count) + ' خلل</span>'}</div></div>`;
        $('tb_metrics_routes').innerHTML = Object.entries(m.routes || {}).slice(0, 20).map(([k, v]) => `<tr><td><span class="cur-chip">${esc(k)}</span></td><td>${esc(v.count)}</td><td>${v.errors > 0 ? '<span class="warn">' + esc(v.errors) + '</span>' : '0'}</td><td>${esc(v.p50_ms)}</td><td>${esc(v.p95_ms)}</td><td>${esc(v.p99_ms)}</td></tr>`).join('');
      } catch (_) {}
    }

    /* ==================== STANDARD BUSINESS ACTIONS ==================== */
    async function addTrip() { return withBusy('add_trip', async () => { try { const r = await req('/api/trips', { method:'POST', body: JSON.stringify({ truck_plate: $('t_plate').value, driver_name: $('t_driver').value, route: $('t_route').value, loaded_liters: parseFloat($('t_lit').value), hours_used: parseFloat($('t_hrs').value || '0'), currency: $('t_cur').value, freight_revenue: parseFloat($('t_rev').value), fuel_cost: parseFloat($('t_fuel').value || '0'), driver_allowance: parseFloat($('t_alw').value || '0'), maintenance_reserve: $('t_m').value === '' ? null : parseFloat($('t_m').value) })}); toast(`تم الحفظ | صافي الربح: ${r.net_profit}`); refresh(); } catch (e) { toast(e.message); } }); }
    async function deliver(id, loaded) { const inp = prompt(t('أدخل اللترات المُسلّمة فعلياً:'), loaded); if (inp === null) return; try { const r = await req(`/api/trips/${id}/deliver`, { method:'POST', body: JSON.stringify({ delivered_liters: parseFloat(inp) }) }); toast(r.exceeds_tolerance ? `تنبيه: الفاقد تجاوز الحد (${r.loss_pct}%)` : `تم التسليم | الفاقد: ${r.loss_pct}%`); refresh(); } catch (e) { toast(e.message); } }
    async function addDeal() { return withBusy('add_deal', async () => { try { const r = await req('/api/deals', { method:'POST', body: JSON.stringify({ deal_type: $('d_type').value, client_name: $('d_cli').value, product: $('d_prd').value, volume: parseFloat($('d_vol').value), unit_price: parseFloat($('d_prc').value), commission_or_margin: parseFloat($('d_mrg').value), currency: $('d_cur').value, delivery_location: $('d_loc').value, payment_method: $('d_pay').value, due_date: $('d_due').value || null, supplier_id: $('d_sup').value ? parseInt($('d_sup').value) : null, override_margin: $('d_ovr').checked })}); toast(r.status); refresh(); } catch (e) { toast(e.message); } }); }
    async function nextDoc(id, cur) { const st = ['LOI_PENDING', 'FCO_SENT', 'NCNDA_IMFPA', 'POP_REVIEW', 'CONTRACTED']; const nxt = st[(st.indexOf(cur) + 1) % st.length]; try { await req(`/api/deals/${id}`, { method:'PATCH', body: JSON.stringify({ docs_stage: nxt }) }); refresh(); } catch (e) { toast(e.message); } }
    async function addHoldingTransfer() { if (!confirm(t('تأكيد تحويل الأرباح إلى ARKANOS HOLDING؟'))) return; return withBusy('holding_transfer', async () => { try { const r = await req('/api/holding/transfer', { method:'POST', headers:{'Idempotency-Key': genKey()}, body: JSON.stringify({ amount: parseFloat($('h_amt').value), currency: $('h_cur').value, allocation_target: $('h_tgt').value, notes: $('h_not').value })}); toast(r.message); refresh(); } catch (e) { toast(e.message); } }); }
    async function addPayment() { return withBusy('add_payment', async () => { const cat = $('p_cat').value, acct = parseInt($('p_acct').value); if (isNaN(acct)) { toast('لا يوجد حساب مناسب للعملة وطريقة الدفع'); return; } try { const r = await req('/api/payments', { method: 'POST', headers: {'Idempotency-Key': genKey()}, body: JSON.stringify({ direction: PAY_RECEIPTS.includes(cat) ? 'IN' : 'OUT', category: cat, amount: $('p_amt').value, currency: $('p_cur').value, method: $('p_method').value, account_id: acct, deal_id: $('p_deal').value ? parseInt($('p_deal').value) : null, trip_id: $('p_trip').value ? parseInt($('p_trip').value) : null, supplier_id: $('p_sup').value ? parseInt($('p_sup').value) : null, counterparty: $('p_cp').value, reference: $('p_ref').value, note: $('p_note').value })}); toast(r.voucher_no + ' — ' + r.message); $('p_amt').value = ''; refresh(); } catch (e) { toast(e.message); } }); }
    async function approvePay(id) { if (!confirm(translateText(`تأكيد اعتماد الدفعة #${id}؟`))) return; return withBusy(`approve_${id}`, async () => { try { const r = await req(`/api/payments/${id}/approve`, { method: 'POST', headers: {'Idempotency-Key': genKey()} }); toast(r.message); refresh(); } catch (e) { toast(e.message); } }); }
    async function rejectPay(id) { const why = prompt(t('سبب الرفض:')); if (why === null) return; return withBusy(`reject_${id}`, async () => { try { const r = await req(`/api/payments/${id}/reject`, { method: 'POST', headers: {'Idempotency-Key': genKey()}, body: JSON.stringify({ reason: why }) }); toast(r.message); refresh(); } catch (e) { toast(e.message); } }); }
    async function reversePay(id) { const why = prompt(t('سبب عكس الدفعة (إلزامي، 3 أحرف على الأقل):')); if (why === null) return; return withBusy(`reverse_${id}`, async () => { try { const r = await req(`/api/payments/${id}/reverse`, { method: 'POST', headers: {'Idempotency-Key': genKey()}, body: JSON.stringify({ reason: why }) }); toast(r.message); refresh(); } catch (e) { toast(e.message); } }); }
    async function addAccount() { return withBusy('add_account', async () => { try { const r = await req('/api/accounts', { method: 'POST', headers: {'Idempotency-Key': genKey()}, body: JSON.stringify({ name: $('acc_name').value, type: $('acc_type').value, currency: $('acc_cur').value, bank_name: $('acc_bank').value, account_ref: $('acc_ref').value }) }); toast(r.message); $('acc_name').value = ''; $('acc_ref').value = ''; refresh(); } catch (e) { toast(e.message); } }); }
    async function toggleAccount(id) { try { await req(`/api/accounts/${id}/toggle`, { method: 'POST' }); refresh(); } catch (e) { toast(e.message); } }
    async function verifyAudit() { try { const r = await req('/api/audit/verify'); toast(r.ok ? `سجل التدقيق سليم (${r.checked} سطر موثّق)` : `خلل في السجل (${r.reason}) عند السطر #${r.broken_at}`); } catch (e) { toast(e.message); } }
    async function createCheckpoint() { try { const r = await req('/api/audit/checkpoint', { method: 'POST' }); toast(`تم توثيق نقطة تحقق #${r.checkpoint_id} حتى السطر #${r.max_audit_id}`); } catch (e) { toast(e.message); } }
    async function setFx() { const v = parseFloat($('fx_val').value); if (isNaN(v) || v <= 0) { toast('أدخل سعرًا صالحًا'); return; } try { const r = await req('/api/fx', { method:'POST', body: JSON.stringify({ currency: $('fx_cur').value, per_usd: v }) }); toast(r.message); $('fx_val').value = ''; refresh(); } catch (e) { toast(e.message); } }
    async function cancelTrip(id) { if (!confirm(t('إلغاء هذه الرحلة؟'))) return; try { const r = await req(`/api/trips/${id}/cancel`, { method:'POST' }); toast(r.message); refresh(); } catch (e) { toast(e.message); } }
    async function cancelDeal(id) { if (!confirm(t('إلغاء هذه الصفقة؟'))) return; try { await req(`/api/deals/${id}`, { method:'PATCH', body: JSON.stringify({ docs_stage: 'CANCELLED' }) }); toast('تم الإلغاء'); refresh(); } catch (e) { toast(e.message); } }
    function payDeal(id) {
      if (CUR_ROLE !== 'holding_ceo' && CUR_ROLE !== 'accountant') { toast('تسجيل الدفعات من صلاحية المحاسب أو المدير التنفيذي'); return; }
      navigate('payments');
      $('p_cat').value = 'DEAL_RECEIPT'; syncPayCategory(); $('p_deal').value = String(id);
      const deal = DASH_DEALS.find(x => x.id === id);
      if (deal && deal.currency) { $('p_cur').value = deal.currency; fillAccounts(); }
      $('p_amt').focus();
    }
    async function addMaint() { try { await req('/api/maintenance', { method:'POST', body: JSON.stringify({ truck_plate: $('m_plate').value, service_type: $('m_type').value, cost: parseFloat($('m_cost').value), currency: $('m_cur').value, hours_at_service: parseFloat($('m_hrs').value || '0') })}); toast('تم تسجيل الصيانة'); refresh(); } catch (e) { toast(e.message); } }
    async function changePassword() { const o = prompt(t('كلمة المرور الحالية:')); if (o === null) return; const n = prompt(t('كلمة المرور الجديدة (10 أحرف على الأقل):')); if (n === null) return; try { const r = await req('/api/auth/change-password', { method:'POST', body: JSON.stringify({ old_password: o, new_password: n }) }); toast(r.message); } catch (e) { toast(e.message); } }
    async function addTruck() { try { await req('/api/trucks', { method:'POST', body: JSON.stringify({ plate_number: $('tk_p').value, service_interval_hours: parseFloat($('tk_i').value) }) }); toast('تمت الإضافة'); refresh(); } catch (e) { toast(e.message); } }
    async function addSupplier() { try { await req('/api/suppliers', { method:'POST', body: JSON.stringify({ name: $('sp_n').value, country: $('sp_c').value, supply_mode: 'VESSEL', chain_hops: 1, pop_verified: false }) }); toast('تمت الإضافة'); refresh(); } catch (e) { toast(e.message); } }

    let SSE_SRC = null;
    function connectLiveEvents() {
      if (!SSE_ALLOWED || SSE_SRC || typeof EventSource === 'undefined') return;
      try {
        SSE_SRC = new EventSource('/api/events/stream');
        ['payment.created', 'payment.approved', 'payment.reversed', 'fx.updated', 'market.ingested', 'anomaly.detected'].forEach(ev => SSE_SRC.addEventListener(ev, () => refresh()));
      } catch (_) {}
    }

    async function loadEnterpriseIntel(isCeo) {
      _TAB_TS.intelligence = Date.now();
      const tasks = [
        req('/api/data/sources').then(s => {
          $('tb_sources').innerHTML = s.sources.map(x => {
            const fr = x.freshness || {};
            const fCls = fr.is_stale ? 'warn' : 'ok';
            return `<tr><td><strong>${esc(x.name)}</strong></td><td>${esc(x.category)}</td><td><span class="info-badge">${esc(x.status)}</span></td><td><span class="${fCls}">${esc(fr.freshness_state || 'UNVERIFIED')}</span></td><td>${esc(Math.round((x.reliability_score || 0) * 100))}%</td></tr>`;
          }).join('') || '<tr><td colspan="5" style="color:var(--text-sec);text-align:center;">لا توجد مصادر</td></tr>';
        }).catch(() => {}),
      ];
      if (isCeo) {
        tasks.push(
          req('/api/security/anomalies').then(a => {
            $('tb_anomalies').innerHTML = a.anomalies.map(x => `<tr><td>${esc(x.detected_at)}</td><td><strong>${esc(x.rule_code)}</strong></td><td><span class="${x.severity === 'HIGH' || x.severity === 'CRITICAL' ? 'no' : 'warn'}">${esc(x.severity)}</span></td><td>${esc(x.summary)}</td><td>${esc(x.status)}</td><td>${x.status === 'OPEN' ? `<button class="btn btn-sec btn-sm" onclick="resolveAnomaly(${Number(x.id)}, 'RESOLVED')">إغلاق</button> <button class="btn btn-neutral btn-sm" onclick="resolveAnomaly(${Number(x.id)}, 'FALSE_POSITIVE')">كاذب</button>` : '—'}</td></tr>`).join('') || '<tr><td colspan="6"><span class="ok">✓ لا توجد أنماط شاذة مفتوحة</span></td></tr>';
          }).catch(() => {})
        );
      }
      await Promise.all(tasks);
    }

    async function askAi() {
      const q = $('ai_q').value.trim(); if (!q) return;
      try {
        const r = await req('/api/ai/query', { method: 'POST', body: JSON.stringify({ question: q }) });
        if (r.blocked_injection) {
          $('ai_out').innerHTML = `<div class="no">! ${esc(r.answer)}</div>`;
          return;
        }
        const badgeCls = { VERIFIED_FACT: 'ok', SOURCE_REPORTED: 'info-badge', ACCESS_RESTRICTED: 'no', UNKNOWN: 'warn' };
        const factsHtml = (r.facts || []).map(f => `<div style="padding:8px 0;border-bottom:1px solid var(--border);"><span class="${badgeCls[f.fact_type] || 'gold-badge'}">${esc(f.fact_type)}</span> <strong>${esc(f.source || '')}</strong><div style="margin-top:4px;font-size:12.5px;color:var(--text-main);">${esc(typeof f.value === 'object' ? JSON.stringify(f.value) : f.value)}</div></div>`).join('');
        $('ai_out').innerHTML = `<div style="margin-bottom:8px;font-size:12px;color:var(--text-sec);">المصادر: ${esc((r.sources || []).join('، ') || 'لا يوجد')}</div>` + (factsHtml || '<span class="warn">لم تتوفر نتائج مطابقة</span>');
      } catch (e) { toast(e.message); }
    }

    applyI18n(document.body);
    (async () => {
      if (!document.cookie.includes('arkanos_has_session=1')) return;
      try {
        const me = await req('/api/auth/me');
        if (me && me.role) CUR_ROLE = me.role;
        mountAppShell();
        $('login_stage').classList.add('hidden');
        $('app').classList.remove('hidden');
        navigate(location.hash.replace('#', '') || 'overview', false, true);
        await refresh();
        applyI18n(document.body);
      } catch (_) {
        document.cookie = 'arkanos_has_session=; Path=/; Max-Age=0; SameSite=Strict';
        applyI18n(document.body);
      }
    })();
  </script>
</body>
</html>""".replace("__I18N_SCRIPT__", build_i18n_js())


def _compact_html_markup(html: str) -> str:
    """Safely trim HTML/CSS comments & excess indentation for lighter delivery."""
    idx = html.find("<script>")
    if idx == -1:
        return html
    head_body, script_tail = html[:idx], html[idx:]
    head_body = re.sub(r"<!--.*?-->", "", head_body, flags=re.S)
    head_body = re.sub(
        r"<style>(.*?)</style>",
        lambda m: "<style>" + re.sub(r"\s+", " ", re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S)).strip() + "</style>",
        head_body,
        flags=re.S,
    )
    head_body = "\n".join(line.strip() for line in head_body.splitlines() if line.strip())
    # Safely trim leading spaces and standalone full-line // comments inside <script>
    js_lines = []
    for ln in script_tail.splitlines():
        s = ln.strip()
        if not s or s.startswith("//"):
            continue
        js_lines.append(s)
    return head_body + "\n" + "\n".join(js_lines)


UI_HTML = _compact_html_markup(_RAW_UI_HTML)
