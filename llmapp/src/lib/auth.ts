const TOKEN_KEY = "llm_therapist_token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function removeToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type UserMe = { name: string; email: string; patient_id: string };

export async function fetchMe(token: string): Promise<UserMe> {
  const res = await fetch(`${API_URL}/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error("Unauthorized");
  return res.json();
}

export type SessionSummary = { id: string; title: string; updated_at: string };
export type SessionDetail = { id: string; title: string; messages: { role: string; content: string }[]; created_at: string; updated_at: string };

export async function fetchSessions(token: string): Promise<SessionSummary[]> {
  const res = await fetch(`${API_URL}/chat/sessions`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error("Failed to load sessions");
  return res.json();
}

export async function createSession(token: string, title?: string): Promise<SessionDetail> {
  const res = await fetch(`${API_URL}/chat/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ title: title || "New chat" }),
  });
  if (!res.ok) throw new Error("Failed to create session");
  return res.json();
}

export async function fetchSession(token: string, sessionId: string): Promise<SessionDetail> {
  const res = await fetch(`${API_URL}/chat/sessions/${sessionId}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error("Failed to load session");
  return res.json();
}

export type UploadRagResult = { uploaded: string[]; ingested: string[]; skipped: string[]; errors: string[] };

export async function uploadToRag(token: string, files: File[]): Promise<UploadRagResult> {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  const res = await fetch(`${API_URL}/admin/upload`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

export type IngestedFileEntry = { file_key: string; filename: string; ingested_at?: string };

export async function fetchIngestedFiles(token: string): Promise<IngestedFileEntry[]> {
  const res = await fetch(`${API_URL}/admin/ingested-files`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error("Failed to load ingested files");
  const data = await res.json();
  return data.files ?? [];
}

// --- Patient documents (normal user: stored by patient_id, encrypted) ---
export type MyDocumentEntry = { document_id: string; filename: string; content_type?: string; uploaded_at?: string };

export async function fetchMyDocuments(token: string): Promise<MyDocumentEntry[]> {
  const res = await fetch(`${API_URL}/documents`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error("Failed to load my documents");
  const data = await res.json();
  return data.documents ?? [];
}

export async function uploadMyDocuments(token: string, files: File[]): Promise<{ uploaded: string[]; errors: string[] }> {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  const res = await fetch(`${API_URL}/documents/upload`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

/** Download a document (requires token; use fetch with Bearer in app). */
export function getDocumentDownloadUrl(documentId: string): string {
  return `${API_URL}/documents/${documentId}/download`;
}

/** Delete a chat session by ID. Returns true if deleted successfully. */
export async function deleteSession(token: string, sessionId: string): Promise<boolean> {
  const res = await fetch(`${API_URL}/chat/sessions/${sessionId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  return res.ok || res.status === 204;
}

/** Delete a patient document by ID. */
export async function deleteDocument(token: string, documentId: string): Promise<boolean> {
  const res = await fetch(`${API_URL}/documents/${documentId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  return res.ok || res.status === 204;
}
