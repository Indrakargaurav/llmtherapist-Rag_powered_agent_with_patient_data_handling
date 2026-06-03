"use client";

import { useState, useCallback, useRef, useEffect } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useRouter } from "next/navigation";
import {
  API_URL,
  getToken,
  removeToken,
  fetchMe,
  fetchSessions,
  createSession,
  fetchSession,
  uploadToRag,
  fetchIngestedFiles,
  fetchMyDocuments,
  uploadMyDocuments,
  getDocumentDownloadUrl,
  deleteSession,
  deleteDocument,
  type UserMe,
  type SessionSummary,
  type IngestedFileEntry,
  type MyDocumentEntry,
} from "@/lib/auth";

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = reader.result as string;
      resolve(result.split(",")[1] ?? "");
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

type Message = { role: "user" | "assistant"; content: string; safety?: boolean; timestamp?: Date };
type Snippet = { id: string; text: string; metadata: Record<string, unknown>; score?: number };
type AttachedFile = { file: File; id: string };

function formatTime(d?: Date) {
  if (!d) return "";
  return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

const MAX_FILE_SIZE_MB = 10;
const MAX_FILES = 5;

export default function ChatPage() {
  const router = useRouter();
  const tokenRef = useRef<string | null>(null);
  const [user, setUser] = useState<UserMe | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [snippets, setSnippets] = useState<Snippet[]>([]);
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [attachments, setAttachments] = useState<AttachedFile[]>([]);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const ragUploadRef = useRef<HTMLInputElement>(null);
  const [ragUploading, setRagUploading] = useState(false);
  const [ragMessage, setRagMessage] = useState<string | null>(null);
  const [ingestedFiles, setIngestedFiles] = useState<IngestedFileEntry[]>([]);
  const [ingestedFilesOpen, setIngestedFilesOpen] = useState(false);
  const [myDocuments, setMyDocuments] = useState<MyDocumentEntry[]>([]);
  const [myDocumentsOpen, setMyDocumentsOpen] = useState(false);
  const docUploadRef = useRef<HTMLInputElement>(null);
  const [docUploading, setDocUploading] = useState(false);
  const [docMessage, setDocMessage] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [darkMode, setDarkMode] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [docSearch, setDocSearch] = useState("");
  const [previewDoc, setPreviewDoc] = useState<MyDocumentEntry | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    const token = getToken();
    if (!token) { router.replace("/login"); return; }
    tokenRef.current = token;
    fetchMe(token)
      .then((me) => {
        setUser(me);
        fetchMyDocuments(token).then(setMyDocuments).catch(() => setMyDocuments([]));
        if (me.email === "admin@gmail.com") {
          fetchIngestedFiles(token).then(setIngestedFiles).catch(() => setIngestedFiles([]));
        }
        return fetchSessions(token);
      })
      .then((list) => setSessions(list))
      .catch(() => { removeToken(); router.replace("/login"); })
      .finally(() => setAuthChecking(false));
  }, [router]);

  const loadSession = useCallback((sessionId: string) => {
    const token = tokenRef.current || getToken();
    if (!token) return;
    setCurrentSessionId(sessionId);
    fetchSession(token, sessionId)
      .then((s) => setMessages(s.messages.map((m) => ({ role: m.role as "user" | "assistant", content: m.content }))))
      .catch(() => setMessages([]));
  }, []);

  const startNewChat = useCallback(async () => {
    const token = tokenRef.current || getToken();
    if (!token) return;
    try {
      const session = await createSession(token);
      setCurrentSessionId(session.id);
      setMessages([]);
      setSessions((prev) => [{ id: session.id, title: session.title, updated_at: session.updated_at }, ...prev]);
    } catch {
      setCurrentSessionId(null);
      setMessages([]);
    }
  }, []);

  const checkHealth = useCallback(async () => {
    try {
      const r = await fetch(`${API_URL}/health`);
      setBackendOk(r.ok);
      return r.ok;
    } catch {
      setBackendOk(false);
      return false;
    }
  }, []);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const chosen = e.target.files;
    if (!chosen?.length) return;
    const next: AttachedFile[] = [];
    const maxBytes = MAX_FILE_SIZE_MB * 1024 * 1024;
    for (let i = 0; i < chosen.length && attachments.length + next.length < MAX_FILES; i++) {
      const file = chosen[i];
      if (file.size > maxBytes) continue;
      next.push({ file, id: `${file.name}-${Date.now()}-${i}` });
    }
    setAttachments((prev) => [...prev, ...next].slice(0, MAX_FILES));
    e.target.value = "";
  };

  const removeAttachment = (id: string) => {
    setAttachments((prev) => prev.filter((a) => a.id !== id));
  };

  const sendMessage = async () => {
    const q = input.trim();
    if ((!q && attachments.length === 0) || loading || !user) return;
    const token = tokenRef.current || getToken();
    if (!token) return;
    let sessionId = currentSessionId;
    if (!sessionId) {
      try {
        const session = await createSession(token);
        sessionId = session.id;
        setCurrentSessionId(sessionId);
        setSessions((prev) => [{ id: session.id, title: session.title, updated_at: session.updated_at }, ...prev]);
      } catch {
        setMessages((prev) => [...prev, { role: "assistant", content: "Failed to create chat session. Please try again." }]);
        return;
      }
    }
    setInput("");
    const historyForApi = messages.map((m) => ({ role: m.role, content: m.content }));
    const fileNames = attachments.map((a) => a.file.name);
    const userMsg = q
      ? (fileNames.length ? `${q}\n\n📎 ${fileNames.join(", ")}` : q)
      : `📎 ${fileNames.join(", ")}`;
    setMessages((prev) => [...prev, { role: "user", content: userMsg, timestamp: new Date() }]);
    const filesToSend = [...attachments];
    setAttachments([]);
    setLoading(true);
    setSnippets([]);
    try {
      const attachmentPayload = await Promise.all(
        filesToSend.map(async (a) => ({ filename: a.file.name, content_base64: await fileToBase64(a.file) }))
      );

      // Also store files in MongoDB via /documents/upload (so they appear in My Reports)
      if (filesToSend.length > 0) {
        try {
          await uploadMyDocuments(token, filesToSend.map((a) => a.file));
        } catch { /* non-critical — chat still works */ }
      }

      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({
          user_query: q || "I've attached some files. Please review them.",
          patient_id: user.patient_id,
          patient_name: user.name,
          session_id: sessionId,
          messages: historyForApi,
          attachments: attachmentPayload.length ? attachmentPayload : undefined,
        }),
      });
      if (!res.ok) throw new Error(res.statusText);
      const data = await res.json();
      const answer = data.answer ?? "";
      const safety = data.safety_flags?.suicidal_ideation === true;
      setMessages((prev) => [...prev, { role: "assistant", content: answer, safety, timestamp: new Date() }]);
      if (Array.isArray(data.retrieved_snippets)) {
        setSnippets(
          data.retrieved_snippets.map((s: { id: string; text: string; metadata?: Record<string, unknown>; score?: number }) => ({
            id: s.id, text: s.text, metadata: s.metadata || {}, score: s.score,
          }))
        );
      }
    } catch (e) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `Error: ${e instanceof Error ? e.message : "Request failed"}. Is the backend at ${API_URL} running?` },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = () => { removeToken(); router.replace("/login"); };

  const handleDeleteSession = useCallback(async (e: React.MouseEvent, sessionId: string) => {
    e.stopPropagation(); // don't trigger the "load session" click
    if (!confirm("Delete this chat? This cannot be undone.")) return;
    const token = tokenRef.current || getToken();
    if (!token) return;
    await deleteSession(token, sessionId);
    setSessions((prev) => prev.filter((s) => s.id !== sessionId));
    if (currentSessionId === sessionId) {
      setCurrentSessionId(null);
      setMessages([]);
    }
  }, [currentSessionId]);

  const isAdmin = user?.email === "admin@gmail.com";

  // Dark mode toggle
  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
  }, [darkMode]);

  // Auto-resize textarea
  const resizeTextarea = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  };

  // Copy message to clipboard
  const copyMessage = (content: string, idx: number) => {
    navigator.clipboard.writeText(content).then(() => {
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx(null), 2000);
    });
  };

  // Paste image from clipboard
  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = Array.from(e.clipboardData.items);
    const imageItems = items.filter((it) => it.type.startsWith("image/"));
    if (!imageItems.length) return;
    e.preventDefault();
    const next: AttachedFile[] = [];
    for (const item of imageItems) {
      if (attachments.length + next.length >= MAX_FILES) break;
      const file = item.getAsFile();
      if (!file) continue;
      const named = new File([file], `pasted-image-${Date.now()}.png`, { type: file.type });
      next.push({ file: named, id: `paste-${Date.now()}-${Math.random()}` });
    }
    if (next.length) setAttachments((prev) => [...prev, ...next].slice(0, MAX_FILES));
  };

  // Drag-and-drop handlers
  const handleDragOver = (e: React.DragEvent) => { e.preventDefault(); setDragOver(true); };
  const handleDragLeave = (e: React.DragEvent) => { e.preventDefault(); setDragOver(false); };
  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const files = Array.from(e.dataTransfer.files);
    const maxBytes = MAX_FILE_SIZE_MB * 1024 * 1024;
    const next: AttachedFile[] = [];
    for (const file of files) {
      if (attachments.length + next.length >= MAX_FILES) break;
      if (file.size > maxBytes) continue;
      next.push({ file, id: `drop-${file.name}-${Date.now()}` });
    }
    if (next.length) setAttachments((prev) => [...prev, ...next].slice(0, MAX_FILES));
  };

  // Delete document
  const handleDeleteDocument = async (documentId: string) => {
    if (!confirm("Delete this document? This cannot be undone.")) return;
    const token = tokenRef.current || getToken();
    if (!token) return;
    const ok = await deleteDocument(token, documentId);
    if (ok) {
      setMyDocuments((prev) => prev.filter((d) => d.document_id !== documentId));
      if (previewDoc?.document_id === documentId) { setPreviewDoc(null); setPreviewUrl(null); }
    } else {
      setDocMessage("Delete failed — the server may not support this yet.");
    }
  };

  // Open preview — re-type the blob so the browser renders it instead of downloading
  const PREVIEW_MIME: Record<string, string> = {
    PDF: "application/pdf",
    JPG: "image/jpeg", JPEG: "image/jpeg",
    PNG: "image/png", GIF: "image/gif", WEBP: "image/webp",
  };
  const handlePreviewDoc = async (doc: MyDocumentEntry) => {
    const token = tokenRef.current || getToken();
    if (!token) return;
    setPreviewDoc(doc);
    setPreviewUrl(null);
    try {
      const res = await fetch(getDocumentDownloadUrl(doc.document_id), { headers: { Authorization: `Bearer ${token}` } });
      const raw = await res.blob();
      const ext = doc.filename.split(".").pop()?.toUpperCase() ?? "";
      const mime = PREVIEW_MIME[ext] || raw.type || "application/octet-stream";
      const typed = new Blob([raw], { type: mime });
      setPreviewUrl(URL.createObjectURL(typed));
    } catch {
      setPreviewUrl(null);
    }
  };

  const handleMyDocumentsUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);  // snapshot before reset
    e.target.value = "";  // reset input so same file can be re-selected later
    if (!files.length || !user) return;
    setDocMessage(null);
    setDocUploading(true);
    const token = tokenRef.current || getToken();
    if (!token) return;
    try {
      const result = await uploadMyDocuments(token, files);
      setDocMessage(
        result.uploaded?.length ? `Uploaded ${result.uploaded.length} file(s).`
          : result.errors?.length ? result.errors.join("; ") : "Done."
      );
      fetchMyDocuments(token).then(setMyDocuments).catch(() => {});
    } catch (err) {
      setDocMessage(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setDocUploading(false);
    }
  };

  const handleRagFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files?.length || !user) return;
    e.target.value = "";
    setRagMessage(null);
    setRagUploading(true);
    const token = tokenRef.current || getToken();
    if (!token) return;
    try {
      const result = await uploadToRag(token, Array.from(files));
      const parts = [];
      if (result.uploaded?.length) parts.push(`Uploaded: ${result.uploaded.join(", ")}`);
      if (result.ingested?.length) parts.push(`Ingested: ${result.ingested.join(", ")}`);
      if (result.errors?.length) parts.push(`Errors: ${result.errors.join("; ")}`);
      setRagMessage(parts.length ? parts.join(". ") : "Done.");
      fetchIngestedFiles(token).then(setIngestedFiles).catch(() => {});
    } catch (err) {
      setRagMessage(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setRagUploading(false);
    }
  };

  if (authChecking || !user) {
    return (
      <div className="min-h-screen bg-luxury flex items-center justify-center">
        <div className="flex flex-col items-center gap-4">
          <div className="w-12 h-12 rounded-2xl bg-brand-gradient flex items-center justify-center shadow-violet animate-pulse">
            <svg className="w-6 h-6 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M4.318 6.318a4.5 4.5 0 000 6.364L12 20.364l7.682-7.682a4.5 4.5 0 00-6.364-6.364L12 7.636l-1.318-1.318a4.5 4.5 0 00-6.364 0z" />
            </svg>
          </div>
          <p className="text-slate-400 text-sm font-medium">Loading your session…</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen bg-luxury overflow-hidden">

      {/* ── SIDEBAR ─────────────────────────────────────────── */}
      <aside className={`shrink-0 flex flex-col sidebar-luxury transition-all duration-300 ${sidebarOpen ? "w-64" : "w-0 overflow-hidden"}`}>

        {/* Sidebar header */}
        <div className="px-4 py-4 border-b border-violet-100/60">
          <div className="flex items-center gap-2.5 mb-3">
            <div className="w-8 h-8 rounded-xl bg-brand-gradient flex items-center justify-center shadow-violet shrink-0">
              <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M4.318 6.318a4.5 4.5 0 000 6.364L12 20.364l7.682-7.682a4.5 4.5 0 00-6.364-6.364L12 7.636l-1.318-1.318a4.5 4.5 0 00-6.364 0z" />
              </svg>
            </div>
            <div>
              <span className="text-slate-800 font-bold text-sm">LLM-Therapist</span>
              <p className="text-slate-400 text-[10px]">Health Assistant</p>
            </div>
          </div>
          <button
            type="button"
            onClick={startNewChat}
            className="btn-primary w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-sm font-semibold text-white"
          >
            <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 4v16m8-8H4" />
            </svg>
            New chat
          </button>
        </div>

        {/* Sessions list */}
        <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-0.5">
          {sessions.length === 0 && (
            <p className="text-xs text-slate-400 text-center py-4 px-2">No sessions yet. Start a new chat above.</p>
          )}
          {sessions.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => loadSession(s.id)}
              className={`group w-full text-left px-3 py-2.5 rounded-xl text-sm truncate transition-all duration-150 flex items-center gap-2 ${
                currentSessionId === s.id
                  ? "sidebar-session-active font-medium"
                  : "text-slate-600 hover:bg-violet-50/60 hover:text-slate-800"
              }`}
              title={s.title}
            >
              <svg className="w-3.5 h-3.5 shrink-0 opacity-50" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
              </svg>
              <span className="flex-1 truncate">{s.title}</span>
              {/* Delete button — appears on hover */}
              <span
                role="button"
                aria-label="Delete chat"
                onClick={(e) => handleDeleteSession(e, s.id)}
                className="shrink-0 opacity-0 group-hover:opacity-100 p-1 rounded-md hover:bg-red-50 hover:text-red-500 text-slate-400 transition-all"
              >
                <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0" />
                </svg>
              </span>
            </button>
          ))}
        </nav>

        {/* Sidebar footer — user info */}
        <div className="px-4 py-3 border-t border-violet-100/60">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-full bg-brand/10 border border-brand/20 flex items-center justify-center shrink-0">
              <span className="text-brand text-xs font-bold">{user.name.charAt(0).toUpperCase()}</span>
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-slate-800 text-xs font-semibold truncate">{user.name}</p>
              <p className="text-slate-400 text-[10px] font-mono truncate">{user.patient_id}</p>
            </div>
            <button type="button" onClick={handleLogout} title="Logout" className="text-slate-400 hover:text-red-500 transition-colors p-1">
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
              </svg>
            </button>
          </div>
        </div>
      </aside>

      {/* Sidebar toggle when closed */}
      {!sidebarOpen && (
        <button
          type="button"
          onClick={() => setSidebarOpen(true)}
          className="fixed left-3 top-4 z-20 p-2 rounded-xl bg-white border border-violet-100 shadow-luxury text-slate-600 hover:text-brand transition-colors"
          aria-label="Open sidebar"
        >
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" /></svg>
        </button>
      )}

      {/* ── MAIN CONTENT ────────────────────────────────────── */}
      <div className="flex-1 flex flex-col min-w-0">

        {/* Header */}
        <header className="shrink-0 bg-white/80 dark:bg-slate-900/80 backdrop-blur-md border-b border-violet-100/60 dark:border-violet-900/40 shadow-soft">
          <div className="px-4 sm:px-6 py-3 flex items-center justify-between gap-3">

            <div className="flex items-center gap-3">
              {/* Sidebar toggle */}
              <button
                type="button"
                onClick={() => setSidebarOpen((o) => !o)}
                className="p-2 rounded-xl text-slate-500 hover:text-brand hover:bg-violet-50 transition-colors"
                aria-label="Toggle sidebar"
              >
                <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" /></svg>
              </button>

              <div>
                <h1 className="text-slate-900 font-bold text-base leading-none">
                  {currentSessionId ? sessions.find((s) => s.id === currentSessionId)?.title || "Chat" : "LLM-Therapist"}
                </h1>
                <p className="text-slate-400 text-xs mt-0.5">Behavioral health assistant</p>
              </div>
            </div>

            {/* Header actions */}
            <div className="flex items-center gap-2 flex-wrap justify-end">
              {/* Dark mode toggle */}
              <button
                type="button"
                onClick={() => setDarkMode((d) => !d)}
                className="p-2 rounded-xl text-slate-500 hover:text-brand hover:bg-violet-50 dark:text-slate-400 dark:hover:bg-violet-900/20 transition-colors"
                aria-label="Toggle dark mode"
                title={darkMode ? "Light mode" : "Dark mode"}
              >
                {darkMode ? (
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 3v2.25m6.364.386l-1.591 1.591M21 12h-2.25m-.386 6.364l-1.591-1.591M12 18.75V21m-4.773-4.227l-1.591 1.591M5.25 12H3m4.227-4.773L5.636 5.636M15.75 12a3.75 3.75 0 11-7.5 0 3.75 3.75 0 017.5 0z" /></svg>
                ) : (
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M21.752 15.002A9.718 9.718 0 0118 15.75c-5.385 0-9.75-4.365-9.75-9.75 0-1.33.266-2.597.748-3.752A9.753 9.753 0 003 11.25C3 16.635 7.365 21 12.75 21a9.753 9.753 0 009.002-5.998z" /></svg>
                )}
              </button>
              {/* Patient ID badge — visible for all users */}
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white border border-violet-100 shadow-soft">
                <div className="flex flex-col items-end">
                  <span className="text-[10px] text-slate-400 font-medium leading-none">Patient</span>
                  <span className="text-slate-800 font-bold text-xs font-mono leading-tight mt-0.5">{user.patient_id}</span>
                </div>
                <div className="w-6 h-6 rounded-full bg-brand/10 flex items-center justify-center">
                  <span className="text-brand text-[10px] font-bold">{user.name.charAt(0).toUpperCase()}</span>
                </div>
              </div>

              {/* My Medical Reports drawer toggle — upload lives inside the drawer */}
              <button
                type="button"
                onClick={() => { setMyDocumentsOpen(true); setIngestedFilesOpen(false); }}
                className="btn-ghost text-xs font-medium px-3 py-1.5 rounded-lg flex items-center gap-1.5"
              >
                <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M19.5 14.25v-2.625a3.375 3.375 0 00-3.375-3.375h-1.5A1.125 1.125 0 0113.5 7.125v-1.5a3.375 3.375 0 00-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 00-9-9z" /></svg>
                My Reports
                {myDocuments.length > 0 && <span className="px-1.5 py-0.5 rounded-full bg-brand/20 text-brand text-[10px] font-bold">{myDocuments.length}</span>}
              </button>

              {/* Admin only: RAG upload + Check backend */}
              {isAdmin && (
                <>
                  <input ref={ragUploadRef} type="file" accept=".pdf,.txt,.md" multiple className="hidden" onChange={handleRagFileChange} />
                  <button
                    type="button"
                    onClick={() => ragUploadRef.current?.click()}
                    disabled={ragUploading}
                    className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-amber-50 text-amber-700 border border-amber-200 hover:bg-amber-100 transition-colors disabled:opacity-50"
                  >
                    {ragUploading ? "Uploading…" : "Upload Knowledge"}
                  </button>
                  {/* RAG knowledge base drawer toggle */}
                  <button
                    type="button"
                    onClick={() => { setIngestedFilesOpen(true); setMyDocumentsOpen(false); }}
                    className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-amber-50 text-amber-700 border border-amber-200 hover:bg-amber-100 transition-colors flex items-center gap-1.5"
                  >
                    <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 6.042A8.967 8.967 0 006 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 016 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 016-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0018 18a8.967 8.967 0 00-6 2.292m0-14.25v14.25" /></svg>
                    Knowledge Base
                    {ingestedFiles.length > 0 && <span className="px-1.5 py-0.5 rounded-full bg-amber-200 text-amber-800 text-[10px] font-bold">{ingestedFiles.length}</span>}
                  </button>
                  <button
                    type="button"
                    onClick={checkHealth}
                    className="text-xs font-medium px-3 py-1.5 rounded-lg text-slate-600 bg-slate-50 border border-slate-200 hover:border-brand/30 hover:text-brand transition-colors flex items-center gap-1.5"
                  >
                    <span className={`w-1.5 h-1.5 rounded-full inline-block ${backendOk === null ? "bg-slate-400" : backendOk ? "bg-emerald-500" : "bg-red-500"}`} />
                    {backendOk === null ? "Check backend" : backendOk ? "Online" : "Offline"}
                  </button>
                </>
              )}

              {/* Status messages */}
              {docMessage && <span className="text-xs text-slate-500 bg-slate-50 px-2 py-1 rounded max-w-[140px] truncate border border-slate-200" title={docMessage}>{docMessage}</span>}
              {ragMessage && <span className="text-xs text-amber-700 bg-amber-50 px-2 py-1 rounded max-w-[160px] truncate border border-amber-200" title={ragMessage}>{ragMessage}</span>}
            </div>
          </div>
        </header>


        {/* ═══════════════════════════════════════
            SLIDE-OUT DRAWER: My Medical Reports
        ═══════════════════════════════════════ */}
        {myDocumentsOpen && (
          <>
            {/* Backdrop */}
            <div
              className="fixed inset-0 bg-black/20 backdrop-blur-[2px] z-30"
              onClick={() => setMyDocumentsOpen(false)}
            />
            {/* Drawer */}
            <div className="fixed right-0 top-0 h-full w-full sm:w-[400px] z-40 flex flex-col bg-white dark:bg-slate-900 shadow-2xl">
              {/* Drawer header */}
              <div className="flex items-center justify-between px-6 py-5 border-b border-violet-100 dark:border-violet-900/40">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-brand-gradient flex items-center justify-center shadow-violet">
                    <svg className="w-5 h-5 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.8}><path strokeLinecap="round" strokeLinejoin="round" d="M19.5 14.25v-2.625a3.375 3.375 0 00-3.375-3.375h-1.5A1.125 1.125 0 0113.5 7.125v-1.5a3.375 3.375 0 00-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 00-9-9z" /></svg>
                  </div>
                  <div>
                    <h2 className="text-slate-900 font-bold text-base">My Medical Reports</h2>
                    <p className="text-slate-400 text-xs mt-0.5">{myDocuments.length} document{myDocuments.length !== 1 ? "s" : ""} on file</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => { const t = tokenRef.current || getToken(); if (t) fetchMyDocuments(t).then(setMyDocuments).catch(() => {}); }}
                    className="p-2 rounded-lg text-slate-400 hover:text-brand hover:bg-brand/5 transition-colors"
                    title="Refresh"
                  >
                    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182m0-4.991v4.99" /></svg>
                  </button>
                  <button
                    type="button"
                    onClick={() => setMyDocumentsOpen(false)}
                    className="p-2 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
                  >
                    <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" /></svg>
                  </button>
                </div>
              </div>

              {/* Upload CTA + Search */}
              <div className="px-6 py-3 bg-violet-50/50 dark:bg-violet-900/10 border-b border-violet-100 dark:border-violet-900/40 space-y-2">
                <input ref={docUploadRef} type="file" accept=".pdf,.docx,.doc,.jpg,.jpeg,.png,.gif,.webp,.mp4,.avi,.mov,.webm,.mkv,.mpeg,.mp3,.wav,.m4a,.ogg,.flac,.txt,.md" multiple className="hidden" onChange={handleMyDocumentsUpload} />
                <button
                  type="button"
                  onClick={() => docUploadRef.current?.click()}
                  disabled={docUploading}
                  className="btn-primary w-full flex items-center justify-center gap-2 py-2.5 rounded-xl text-sm font-semibold text-white disabled:opacity-60"
                >
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5" /></svg>
                  {docUploading ? "Uploading…" : "Upload new report"}
                </button>
                {docMessage && <p className="text-xs text-center mt-1 text-slate-500 dark:text-slate-400">{docMessage}</p>}
                {/* Search */}
                <div className="relative">
                  <svg className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607z" /></svg>
                  <input
                    type="text"
                    placeholder="Search documents…"
                    value={docSearch}
                    onChange={(e) => setDocSearch(e.target.value)}
                    className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-violet-100 dark:border-violet-800/40 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-300 placeholder:text-slate-400 outline-none focus:border-brand/40 transition-all"
                  />
                </div>
              </div>

              {/* File list */}
              <div className="flex-1 overflow-y-auto px-6 py-4">
                {myDocuments.length === 0 ? (
                  <div className="flex flex-col items-center justify-center h-full text-center py-12">
                    <div className="w-16 h-16 rounded-2xl bg-violet-50 border-2 border-dashed border-violet-200 flex items-center justify-center mb-4">
                      <svg className="w-7 h-7 text-brand/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}><path strokeLinecap="round" strokeLinejoin="round" d="M19.5 14.25v-2.625a3.375 3.375 0 00-3.375-3.375h-1.5A1.125 1.125 0 0113.5 7.125v-1.5a3.375 3.375 0 00-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 00-9-9z" /></svg>
                    </div>
                    <p className="text-slate-600 dark:text-slate-300 font-semibold text-sm">No reports uploaded yet</p>
                    <p className="text-slate-400 text-xs mt-1 max-w-[220px]">Upload your medical reports, test results, or health documents using the button above.</p>
                  </div>
                ) : (() => {
                  const filtered = myDocuments.filter((d) =>
                    d.filename.toLowerCase().includes(docSearch.toLowerCase())
                  );
                  const extConfig: Record<string, { bg: string; text: string; border: string; icon: string }> = {
                    PDF:  { bg: "bg-red-50",    text: "text-red-600",    border: "border-red-100",    icon: "📄" },
                    TXT:  { bg: "bg-slate-50",  text: "text-slate-600",  border: "border-slate-200",  icon: "📝" },
                    MD:   { bg: "bg-purple-50", text: "text-purple-600", border: "border-purple-100", icon: "✍️" },
                    DOC:  { bg: "bg-blue-50",   text: "text-blue-600",   border: "border-blue-100",   icon: "📋" },
                    DOCX: { bg: "bg-blue-50",   text: "text-blue-600",   border: "border-blue-100",   icon: "📋" },
                    JPG:  { bg: "bg-green-50",  text: "text-green-600",  border: "border-green-100",  icon: "🖼️" },
                    JPEG: { bg: "bg-green-50",  text: "text-green-600",  border: "border-green-100",  icon: "🖼️" },
                    PNG:  { bg: "bg-green-50",  text: "text-green-600",  border: "border-green-100",  icon: "🖼️" },
                    GIF:  { bg: "bg-green-50",  text: "text-green-600",  border: "border-green-100",  icon: "🖼️" },
                    WEBP: { bg: "bg-green-50",  text: "text-green-600",  border: "border-green-100",  icon: "🖼️" },
                    MP4:  { bg: "bg-orange-50", text: "text-orange-600", border: "border-orange-100", icon: "🎥" },
                    AVI:  { bg: "bg-orange-50", text: "text-orange-600", border: "border-orange-100", icon: "🎥" },
                    MOV:  { bg: "bg-orange-50", text: "text-orange-600", border: "border-orange-100", icon: "🎥" },
                    WEBM: { bg: "bg-orange-50", text: "text-orange-600", border: "border-orange-100", icon: "🎥" },
                    MKV:  { bg: "bg-orange-50", text: "text-orange-600", border: "border-orange-100", icon: "🎥" },
                  };
                  return filtered.length === 0 ? (
                    <p className="text-center text-sm text-slate-400 py-8">No documents match &ldquo;{docSearch}&rdquo;</p>
                  ) : (
                    <ul className="space-y-2">
                      {filtered.map((d) => {
                        const ext = d.filename.split(".").pop()?.toUpperCase() ?? "FILE";
                        const cfg = extConfig[ext] ?? { bg: "bg-slate-50", text: "text-slate-600", border: "border-slate-200", icon: "📎" };
                        const isImage = ["JPG","JPEG","PNG","GIF","WEBP"].includes(ext);
                        const isPdf = ext === "PDF";
                        const canPreview = isImage || isPdf;
                        return (
                          <li key={d.document_id} className="flex items-center gap-3 p-3 rounded-2xl bg-white dark:bg-slate-800 border border-slate-100 dark:border-slate-700 hover:border-violet-200 dark:hover:border-violet-700 hover:shadow-luxury transition-all group">
                            <div className={`w-10 h-10 rounded-xl ${cfg.bg} border ${cfg.border} flex items-center justify-center shrink-0 text-lg`}>
                              {cfg.icon}
                            </div>
                            <div className="flex-1 min-w-0">
                              <p className="text-slate-800 dark:text-slate-100 font-semibold text-sm truncate" title={d.filename}>{d.filename}</p>
                              <div className="flex items-center gap-2 mt-1">
                                <span className={`text-[9px] font-bold px-1.5 py-0.5 rounded border ${cfg.bg} ${cfg.text} ${cfg.border}`}>{ext}</span>
                                {d.uploaded_at && <span className="text-slate-400 text-[10px]">{new Date(d.uploaded_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span>}
                              </div>
                            </div>
                            {/* Action buttons */}
                            <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-all shrink-0">
                              {canPreview && (
                                <button
                                  type="button"
                                  onClick={() => handlePreviewDoc(d)}
                                  className="p-1.5 rounded-lg text-slate-400 hover:text-brand hover:bg-brand/5 transition-all"
                                  title="Preview"
                                >
                                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M2.036 12.322a1.012 1.012 0 010-.639C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178.07.207.07.431 0 .639C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.963-7.178z" /><path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" /></svg>
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => {
                                  const t = tokenRef.current || getToken();
                                  if (!t) return;
                                  fetch(getDocumentDownloadUrl(d.document_id), { headers: { Authorization: `Bearer ${t}` } })
                                    .then((r) => r.blob())
                                    .then((blob) => { const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = d.filename || "document"; document.body.appendChild(a); a.click(); document.body.removeChild(a); setTimeout(() => URL.revokeObjectURL(url), 1000); })
                                    .catch(() => setDocMessage("Download failed"));
                                }}
                                className="p-1.5 rounded-lg text-slate-400 hover:text-brand hover:bg-brand/5 transition-all"
                                title="Download"
                              >
                                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5M16.5 12L12 16.5m0 0L7.5 12m4.5 4.5V3" /></svg>
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteDocument(d.document_id)}
                                className="p-1.5 rounded-lg text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 transition-all"
                                title="Delete"
                              >
                                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0" /></svg>
                              </button>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  );
                })()}
              </div>
            </div>
          </>
        )}

        {/* ═══════════════════════════════════════
            SLIDE-OUT DRAWER: RAG Knowledge Base (Admin)
        ═══════════════════════════════════════ */}
        {isAdmin && ingestedFilesOpen && (
          <>
            {/* Backdrop */}
            <div
              className="fixed inset-0 bg-black/20 backdrop-blur-[2px] z-30"
              onClick={() => setIngestedFilesOpen(false)}
            />
            {/* Drawer */}
            <div className="fixed right-0 top-0 h-full w-full sm:w-[420px] z-40 flex flex-col bg-white shadow-2xl">
              {/* Drawer header */}
              <div className="flex items-center justify-between px-6 py-5 border-b border-amber-100 bg-gradient-to-r from-amber-50 to-orange-50">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-amber-400 to-orange-500 flex items-center justify-center shadow-gold">
                    <svg className="w-5 h-5 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.8}><path strokeLinecap="round" strokeLinejoin="round" d="M12 6.042A8.967 8.967 0 006 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 016 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 016-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0018 18a8.967 8.967 0 00-6 2.292m0-14.25v14.25" /></svg>
                  </div>
                  <div>
                    <h2 className="text-slate-900 font-bold text-base">RAG Knowledge Base</h2>
                    <p className="text-amber-600 text-xs mt-0.5">{ingestedFiles.length} document{ingestedFiles.length !== 1 ? "s" : ""} ingested · Admin only</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => { const t = tokenRef.current || getToken(); if (t) fetchIngestedFiles(t).then(setIngestedFiles).catch(() => {}); }}
                    className="p-2 rounded-lg text-amber-500 hover:text-amber-700 hover:bg-amber-50 transition-colors"
                    title="Refresh"
                  >
                    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182m0-4.991v4.99" /></svg>
                  </button>
                  <button
                    type="button"
                    onClick={() => setIngestedFilesOpen(false)}
                    className="p-2 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
                  >
                    <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" /></svg>
                  </button>
                </div>
              </div>

              {/* RAG Upload CTA */}
              <div className="px-6 py-3 bg-amber-50/60 border-b border-amber-100">
                <input ref={ragUploadRef} type="file" accept=".pdf,.txt,.md" multiple className="hidden" onChange={handleRagFileChange} />
                <button
                  type="button"
                  onClick={() => ragUploadRef.current?.click()}
                  disabled={ragUploading}
                  className="w-full flex items-center justify-center gap-2 py-2.5 rounded-xl text-sm font-semibold bg-gradient-to-r from-amber-500 to-orange-500 text-white shadow-gold hover:from-amber-600 hover:to-orange-600 disabled:opacity-60 transition-all"
                >
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5" /></svg>
                  {ragUploading ? "Ingesting…" : "Upload to knowledge base"}
                </button>
                {ragMessage && <p className="text-xs text-center mt-2 text-amber-700">{ragMessage}</p>}
              </div>

              {/* Ingested file list */}
              <div className="flex-1 overflow-y-auto px-6 py-4">
                {ingestedFiles.length === 0 ? (
                  <div className="flex flex-col items-center justify-center h-full text-center py-12">
                    <div className="w-16 h-16 rounded-2xl bg-amber-50 border-2 border-dashed border-amber-200 flex items-center justify-center mb-4">
                      <svg className="w-7 h-7 text-amber-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}><path strokeLinecap="round" strokeLinejoin="round" d="M12 6.042A8.967 8.967 0 006 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 016 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 016-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0018 18a8.967 8.967 0 00-6 2.292m0-14.25v14.25" /></svg>
                    </div>
                    <p className="text-slate-600 font-semibold text-sm">No files ingested yet</p>
                    <p className="text-slate-400 text-xs mt-1 max-w-[220px]">Upload PDF, TXT, or MD files above to populate the RAG knowledge base.</p>
                  </div>
                ) : (
                  <ul className="space-y-2">
                    {ingestedFiles.map((f, i) => {
                      const ext = f.filename.split(".").pop()?.toUpperCase() ?? "FILE";
                      return (
                        <li key={f.file_key ?? i} className="flex items-center gap-4 p-4 rounded-2xl bg-white border border-amber-50 hover:border-amber-200 hover:shadow-gold transition-all">
                          <div className="w-10 h-10 rounded-xl bg-amber-50 border border-amber-100 flex items-center justify-center shrink-0">
                            <span className="text-lg">{ext === "PDF" ? "📄" : ext === "MD" ? "✍️" : "📝"}</span>
                          </div>
                          <div className="flex-1 min-w-0">
                            <p className="text-slate-800 font-semibold text-sm truncate" title={f.filename}>{f.filename}</p>
                            <div className="flex items-center gap-2 mt-1">
                              <span className="text-[9px] font-bold px-1.5 py-0.5 rounded border bg-amber-50 text-amber-700 border-amber-100">{ext}</span>
                              {f.ingested_at && <span className="text-slate-400 text-[10px]">{new Date(f.ingested_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span>}
                            </div>
                          </div>
                          <div className="w-2 h-2 rounded-full bg-emerald-400 shrink-0" title="Ingested" />
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </div>
          </>
        )}

        {/* ── MESSAGES ──────────────────────────────────────── */}
        <div
          className={`flex-1 overflow-y-auto px-4 sm:px-6 py-6 space-y-5 relative transition-colors ${dragOver ? "bg-violet-50/60 dark:bg-violet-900/10" : ""}`}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
        >
          {dragOver && (
            <div className="drag-over-overlay">
              <div className="flex flex-col items-center gap-2 text-brand">
                <svg className="w-10 h-10" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}><path strokeLinecap="round" strokeLinejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5" /></svg>
                <span className="text-sm font-semibold">Drop files to attach</span>
              </div>
            </div>
          )}
          {messages.length === 0 && (
            <div className="flex flex-col items-center justify-center h-full min-h-[300px] text-center">
              <div className="glass-card rounded-3xl p-8 max-w-sm space-y-4">
                <div className="w-16 h-16 rounded-2xl bg-brand-gradient mx-auto flex items-center justify-center shadow-violet">
                  <svg className="w-8 h-8 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M8.625 12a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H8.25m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H12m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0h-.375M21 12c0 4.556-4.03 8.25-9 8.25a9.764 9.764 0 01-2.555-.338A5.972 5.972 0 015.41 20.97a5.969 5.969 0 01-.474-.065 4.48 4.48 0 00.978-2.025c.09-.457-.133-.901-.467-1.226C3.93 16.178 3 14.189 3 12c0-4.556 4.03-8.25 9-8.25s9 3.694 9 8.25z" />
                  </svg>
                </div>
                <div>
                  <h2 className="text-slate-800 font-bold text-lg">Hello, {user.name.split(" ")[0]} 👋</h2>
                  <p className="text-slate-500 text-sm mt-1.5 leading-relaxed">
                    I&apos;m your behavioral health assistant. Ask me anything about mental health, coping strategies, or your personal health data.
                  </p>
                </div>
                <div className="grid grid-cols-1 gap-2 text-left">
                  {["How can I manage anxiety?", "Tell me about my vitals", "What are good coping strategies?"].map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => setInput(s)}
                      className="text-xs px-3 py-2 rounded-xl bg-violet-50 border border-violet-100 text-brand hover:bg-violet-100 transition-colors text-left"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {messages.map((m, i) => (
            <div key={i} className={`animate-fade-in-up flex gap-3 ${m.role === "user" ? "flex-row-reverse" : ""}`}>
              {/* Avatar */}
              <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
                m.role === "user"
                  ? "bg-brand-gradient text-white shadow-violet"
                  : m.safety ? "bg-amber-100 text-amber-700" : "bg-violet-100 text-brand"
              }`}>
                {m.role === "user"
                  ? user.name.charAt(0).toUpperCase()
                  : <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09z" /></svg>
                }
              </div>

              {/* Bubble + timestamp */}
              <div className={`flex flex-col gap-1 max-w-[82%] sm:max-w-[76%] ${m.role === "user" ? "items-end" : "items-start"}`}>
                <div className={`relative group rounded-2xl px-4 py-3 w-full ${
                  m.role === "user"
                    ? "bubble-user rounded-tr-sm"
                    : m.safety ? "bubble-safety rounded-tl-sm" : "bubble-assistant rounded-tl-sm"
                }`}>
                  <div className={`text-[10px] font-semibold uppercase tracking-widest mb-1.5 ${
                    m.role === "user" ? "text-violet-100" : m.safety ? "text-amber-600" : "text-slate-400 dark:text-slate-500"
                  }`}>
                    {m.role === "user" ? "You" : m.safety ? "⚠ Safety Alert" : "Assistant"}
                  </div>
                  {m.role === "user" ? (
                    <div className="whitespace-pre-wrap text-sm leading-relaxed">{m.content}</div>
                  ) : (
                    <>
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={{
                          h1: ({ children }) => <h1 className="text-base font-bold text-slate-800 dark:text-slate-100 mt-4 mb-2 first:mt-0">{children}</h1>,
                          h2: ({ children }) => <h2 className="text-sm font-bold text-slate-800 dark:text-slate-100 mt-4 mb-2 first:mt-0">{children}</h2>,
                          h3: ({ children }) => <h3 className="text-sm font-semibold text-slate-700 dark:text-slate-200 mt-3 mb-1.5 first:mt-0">{children}</h3>,
                          p: ({ children }) => <p className="mb-2 last:mb-0 text-slate-700 dark:text-slate-300">{children}</p>,
                          ul: ({ children }) => <ul className="list-disc list-outside ml-4 mb-2 space-y-1">{children}</ul>,
                          ol: ({ children }) => <ol className="list-decimal list-outside ml-4 mb-2 space-y-1">{children}</ol>,
                          li: ({ children }) => <li className="text-slate-700 dark:text-slate-300">{children}</li>,
                          strong: ({ children }) => <strong className="font-semibold text-slate-800 dark:text-slate-100">{children}</strong>,
                          em: ({ children }) => <em className="italic text-slate-600 dark:text-slate-400">{children}</em>,
                          hr: () => <hr className="border-slate-200 dark:border-slate-700 my-3" />,
                          blockquote: ({ children }) => <blockquote className="border-l-2 border-brand/40 pl-3 italic text-slate-500 my-2">{children}</blockquote>,
                          code: ({ children }) => <code className="bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 rounded px-1 py-0.5 text-xs font-mono">{children}</code>,
                        }}
                      >
                        {m.content}
                      </ReactMarkdown>
                      {/* Copy button — appears on hover */}
                      <button
                        type="button"
                        onClick={() => copyMessage(m.content, i)}
                        className="absolute top-2 right-2 opacity-0 group-hover:opacity-100 p-1.5 rounded-lg bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400 hover:text-brand transition-all"
                        title="Copy"
                      >
                        {copiedIdx === i ? (
                          <svg className="w-3.5 h-3.5 text-emerald-500" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}><path strokeLinecap="round" strokeLinejoin="round" d="M4.5 12.75l6 6 9-13.5" /></svg>
                        ) : (
                          <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M15.666 3.888A2.25 2.25 0 0013.5 2.25h-3c-1.03 0-1.9.693-2.166 1.638m7.332 0c.055.194.084.4.084.612v0a.75.75 0 01-.75.75H9a.75.75 0 01-.75-.75v0c0-.212.03-.418.084-.612m7.332 0c.646.049 1.288.11 1.927.184 1.1.128 1.907 1.077 1.907 2.185V19.5a2.25 2.25 0 01-2.25 2.25H6.75A2.25 2.25 0 014.5 19.5V6.257c0-1.108.806-2.057 1.907-2.185a48.208 48.208 0 011.927-.184" /></svg>
                        )}
                      </button>
                    </>
                  )}
                </div>
                {/* Timestamp */}
                {m.timestamp && (
                  <span className="text-[10px] text-slate-400 px-1">{formatTime(m.timestamp)}</span>
                )}
              </div>
            </div>
          ))}

          {/* Typing indicator */}
          {loading && (
            <div className="animate-fade-in-up flex gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-violet-100 text-brand">
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09z" /></svg>
              </div>
              <div className="bubble-assistant rounded-tl-sm px-4 py-3.5 flex items-center gap-2">
                <span className="text-slate-400 text-xs">Thinking</span>
                <span className="flex gap-1">
                  <span className="loading-dot h-2 w-2 rounded-full bg-brand/50" />
                  <span className="loading-dot h-2 w-2 rounded-full bg-brand/50" />
                  <span className="loading-dot h-2 w-2 rounded-full bg-brand/50" />
                </span>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* ── RAG SOURCES ───────────────────────────────────── */}
        {snippets.length > 0 && (
          <div className="shrink-0 px-4 sm:px-6 pb-2">
            <details className="group rounded-2xl border border-violet-100 bg-white/80 backdrop-blur shadow-soft overflow-hidden">
              <summary className="cursor-pointer list-none px-4 py-3 flex items-center justify-between text-sm font-medium text-slate-700 hover:bg-violet-50/50 transition-colors">
                <span className="flex items-center gap-2">
                  <svg className="h-4 w-4 text-brand" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
                  </svg>
                  <span className="gradient-text font-semibold">Sources</span>
                  <span className="px-1.5 py-0.5 rounded-full bg-brand/10 text-brand text-[10px] font-bold">{snippets.length}</span>
                </span>
                <svg className="h-4 w-4 text-slate-400 group-open:rotate-180 transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                </svg>
              </summary>
              <ul className="border-t border-violet-100 px-4 py-3 space-y-2 max-h-44 overflow-y-auto">
                {snippets.map((s, i) => (
                  <li key={s.id || i} className="text-xs text-slate-600 pl-3 border-l-2 border-brand/30 leading-relaxed py-0.5">
                    {s.text.slice(0, 200)}{s.text.length > 200 ? "…" : ""}
                  </li>
                ))}
              </ul>
            </details>
          </div>
        )}

        {/* ── INPUT AREA ────────────────────────────────────── */}
        <div className="shrink-0 px-4 sm:px-6 py-4 bg-white/60 dark:bg-slate-900/60 backdrop-blur-sm border-t border-violet-100/60 dark:border-violet-900/40">
          {/* Attached files */}
          {attachments.length > 0 && (
            <div className="flex flex-wrap gap-2 mb-3">
              {attachments.map((a) => (
                <span key={a.id} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-violet-50 text-brand text-xs font-medium border border-violet-200">
                  <svg className="h-3.5 w-3.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" /></svg>
                  <span className="truncate max-w-[120px]" title={a.file.name}>{a.file.name}</span>
                  <button type="button" onClick={() => removeAttachment(a.id)} className="ml-0.5 text-brand/60 hover:text-brand transition-colors">
                    <svg className="h-3 w-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}><path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" /></svg>
                  </button>
                </span>
              ))}
              <span className="text-[10px] text-slate-400 self-center">{attachments.length}/{MAX_FILES} · max {MAX_FILE_SIZE_MB}MB each</span>
            </div>
          )}

          <div className="flex flex-col gap-1">
            <div className="flex gap-2 sm:gap-3 items-center">
              {/* File attach button */}
              <input ref={fileInputRef} type="file" multiple accept=".pdf,.docx,.doc,.jpg,.jpeg,.png,.gif,.webp,.mp4,.avi,.mov,.webm,.mkv,.txt,.md,.zip,application/zip" onChange={handleFileChange} className="input-file-hidden" aria-label="Upload file" />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={loading || attachments.length >= MAX_FILES}
                className="shrink-0 p-2.5 rounded-xl border border-violet-100 dark:border-violet-800/40 bg-white dark:bg-slate-800 text-slate-500 dark:text-slate-400 hover:text-brand hover:border-brand/30 hover:bg-violet-50 dark:hover:bg-violet-900/20 disabled:opacity-40 disabled:cursor-not-allowed transition-all shadow-soft"
                title="Attach file"
              >
                <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M18.375 12.739l-7.693 7.693a4.5 4.5 0 01-6.364-6.364l10.94-10.94A3 3 0 1119.5 7.372L8.552 18.32m.009-.01l-.01.01m5.699-9.941l-7.81 7.81a1.5 1.5 0 002.112 2.13" /></svg>
              </button>

              {/* Auto-resize textarea */}
              <textarea
                ref={textareaRef}
                rows={1}
                value={input}
                onChange={(e) => { setInput(e.target.value); resizeTextarea(); }}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); } }}
                onPaste={handlePaste}
                placeholder="Ask about mental health, coping strategies, or your health data…"
                disabled={loading}
                className="chat-textarea flex-1 px-4 py-2.5 rounded-xl border border-violet-100 dark:border-violet-800/40 bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 placeholder:text-slate-400 text-sm shadow-soft focus:border-brand/40 focus:ring-2 focus:ring-brand/10 outline-none disabled:opacity-60 disabled:cursor-not-allowed transition-all"
              />

              {/* Send button */}
              <button
                type="button"
                onClick={sendMessage}
                disabled={loading}
                className="btn-primary shrink-0 px-5 py-2.5 rounded-xl text-white font-semibold text-sm disabled:opacity-50 disabled:cursor-not-allowed disabled:shadow-none disabled:transform-none flex items-center gap-2"
              >
                <span className="hidden sm:inline">Send</span>
                <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M6 12L3.269 3.126A59.768 59.768 0 0121.485 12 59.77 59.77 0 013.27 20.874L5.999 12zm0 0h7.5" /></svg>
              </button>
            </div>
            <span className="text-[10px] text-slate-400 pl-12">Enter to send · Shift+Enter for newline · paste or drop images</span>
          </div>
        </div>
      </div>

      {/* ── PREVIEW MODAL ──────────────────────────────────── */}
      {previewDoc && (
        <>
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4"
            onClick={() => { setPreviewDoc(null); if (previewUrl) URL.revokeObjectURL(previewUrl); setPreviewUrl(null); }}
          >
            <div
              className="bg-white dark:bg-slate-900 rounded-2xl shadow-2xl max-w-3xl w-full max-h-[90vh] flex flex-col overflow-hidden"
              onClick={(e) => e.stopPropagation()}
            >
              {/* Modal header */}
              <div className="flex items-center justify-between px-5 py-4 border-b border-slate-100 dark:border-slate-800 shrink-0">
                <div className="flex items-center gap-3 min-w-0">
                  <span className="text-lg">👁</span>
                  <p className="text-slate-800 dark:text-slate-100 font-semibold text-sm truncate">{previewDoc.filename}</p>
                </div>
                <button
                  type="button"
                  onClick={() => { setPreviewDoc(null); if (previewUrl) URL.revokeObjectURL(previewUrl); setPreviewUrl(null); }}
                  className="p-2 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors shrink-0"
                >
                  <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" /></svg>
                </button>
              </div>
              {/* Modal content */}
              <div className="flex-1 overflow-auto flex items-center justify-center bg-slate-50 dark:bg-slate-950 p-4">
                {!previewUrl ? (
                  <div className="flex flex-col items-center gap-3 text-slate-400">
                    <div className="w-8 h-8 border-2 border-brand/30 border-t-brand rounded-full animate-spin" />
                    <span className="text-sm">Loading preview…</span>
                  </div>
                ) : (() => {
                  const ext = previewDoc.filename.split(".").pop()?.toUpperCase() ?? "";
                  const isImage = ["JPG","JPEG","PNG","GIF","WEBP"].includes(ext);
                  if (isImage) {
                    return <img src={previewUrl} alt={previewDoc.filename} className="max-w-full max-h-full object-contain rounded-lg" />;
                  }
                  return <iframe src={previewUrl} title={previewDoc.filename} className="w-full h-full min-h-[60vh] rounded-lg border-0" />;
                })()}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
