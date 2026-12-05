import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  Home,
  Menu,
  MessageSquareText,
  PlayCircle,
  Search,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { fetchHealth } from "../services/api";

const NAV_ITEMS = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/demo", label: "Try a Demo", icon: PlayCircle },
  { to: "/check", label: "Check a Conversation", icon: ClipboardCheck },
  { to: "/conversations", label: "All Conversations", icon: MessageSquareText },
  { to: "/violations", label: "Issues Found", icon: AlertTriangle },
  { to: "/how-it-works", label: "How It Works", icon: BookOpen },
  { to: "/settings", label: "Settings", icon: Settings },
];

const PAGE_TITLES = [
  { match: /^\/$/, title: "Home" },
  { match: /^\/demo/, title: "Try a Demo" },
  { match: /^\/check/, title: "Check a Conversation" },
  { match: /^\/conversations\/.+/, title: "Conversation Result" },
  { match: /^\/conversations/, title: "All Conversations" },
  { match: /^\/violations/, title: "Issues Found" },
  { match: /^\/how-it-works/, title: "How It Works" },
  { match: /^\/settings/, title: "Settings" },
];

export function DashboardLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [health, setHealth] = useState({ status: "checking" });

  useEffect(() => {
    let active = true;
    const check = () => {
      fetchHealth()
        .then((data) => active && setHealth(data))
        .catch(() => active && setHealth({ status: "offline" }));
    };
    check();
    const timer = setInterval(check, 30000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const currentTitle =
    PAGE_TITLES.find((p) => p.match.test(location.pathname))?.title || "VoiceGuard";

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    if (searchQuery.trim()) {
      navigate(`/conversations?search=${encodeURIComponent(searchQuery.trim())}`);
    } else {
      navigate("/conversations");
    }
  };

  const isOnline = health.status === "healthy";

  const navContent = (
    <div className="flex h-full flex-col bg-white border-r border-slate-200">
      <div className="flex h-14 items-center gap-2.5 border-b border-slate-200 px-4">
        <div className="flex h-7 w-7 items-center justify-center rounded bg-blue-600 text-white">
          <ShieldCheck className="h-4 w-4" />
        </div>
        <div>
          <span className="text-sm font-semibold tracking-tight text-slate-900 block leading-none">
            VoiceGuard
          </span>
          <span className="text-[11px] text-slate-500 leading-none">AI Safety Monitor</span>
        </div>
      </div>

      <nav className="flex-1 space-y-0.5 px-2.5 py-3">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-blue-50 text-blue-700"
                    : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-slate-200 p-3 text-xs text-slate-500">
        <div className="flex items-center justify-between">
          <span>System Status</span>
          <span className={isOnline ? "text-emerald-700 font-medium" : "text-amber-700 font-medium"}>
            {isOnline ? "Online" : health.status === "checking" ? "Checking" : "Offline"}
          </span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-slate-50">
      <aside className="hidden lg:block lg:w-60 lg:shrink-0">{navContent}</aside>

      {sidebarOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setSidebarOpen(false)} />
          <div className="relative w-60 max-w-xs z-50">
            <button
              onClick={() => setSidebarOpen(false)}
              className="absolute right-2 top-3.5 rounded p-1 text-slate-500 hover:bg-slate-100"
            >
              <X className="h-4 w-4" />
            </button>
            {navContent}
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-4 border-b border-slate-200 bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <h1 className="text-base font-semibold text-slate-900 truncate">{currentTitle}</h1>
          </div>

          <div className="flex items-center gap-3">
            <form onSubmit={handleSearchSubmit} className="hidden sm:flex items-center relative">
              <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Find a conversation..."
                className="w-52 rounded-md border border-slate-200 bg-slate-50 pl-8 pr-3 py-1.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none"
              />
            </form>

            <div className="flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs">
              <CheckCircle2 className={`h-3.5 w-3.5 ${isOnline ? "text-emerald-600" : "text-amber-600"}`} />
              <span className="text-slate-700 font-medium hidden md:inline">
                {isOnline ? "Ready" : "Unavailable"}
              </span>
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-6xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
