import type {
  AudioOverviewData,
  ChatResponse,
  DocumentInfo,
  FlashcardsData,
  MindmapData,
  Notebook,
  QuizData,
  ReportData,
} from "./types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** 401 vom Backend: Token fehlt/abgelaufen — die UI schickt zurück zum Login. */
export class UnauthorizedError extends Error {
  constructor(message = "Sitzung abgelaufen — bitte neu anmelden.") {
    super(message);
    this.name = "UnauthorizedError";
  }
}

type TokenProvider = () => Promise<string | null>;
let tokenProvider: TokenProvider = async () => null;
let onUnauthorized: () => void = () => {};

/** Wird vom AuthGate gesetzt: liefert das (auto-refreshte) Supabase-Access-Token. */
export function setTokenProvider(provider: TokenProvider): void {
  tokenProvider = provider;
}

export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler;
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  const token = await tokenProvider();
  const withAuth: RequestInit | undefined = token
    ? {
        ...init,
        headers: {
          ...(init?.headers as Record<string, string> | undefined),
          Authorization: `Bearer ${token}`,
        },
      }
    : init;
  const response = await fetch(`${BASE}${path}`, withAuth);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (response.status === 401) {
      onUnauthorized();
      throw new UnauthorizedError(body?.detail);
    }
    throw new Error(body?.detail ?? `HTTP ${response.status}`);
  }
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await send(path, init);
  return response.json() as Promise<T>;
}

async function requestVoid(path: string, init?: RequestInit): Promise<void> {
  await send(path, init);
}

export function createNotebook(name: string): Promise<Notebook> {
  return request("/notebooks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function listNotebooks(): Promise<Notebook[]> {
  return request("/notebooks");
}

export function listDocuments(notebookId: string): Promise<DocumentInfo[]> {
  return request(`/notebooks/${notebookId}/documents`);
}

export function uploadFile(notebookId: string, file: File): Promise<DocumentInfo> {
  const form = new FormData();
  form.append("file", file);
  return request(`/notebooks/${notebookId}/documents`, { method: "POST", body: form });
}

export function pasteText(
  notebookId: string,
  name: string,
  text: string,
): Promise<DocumentInfo> {
  return request(`/notebooks/${notebookId}/documents/text`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, text }),
  });
}

export function createAudioOverview(notebookId: string): Promise<AudioOverviewData> {
  return request(`/notebooks/${notebookId}/audio-overview`, { method: "POST" });
}

export function suggestedQuestions(notebookId: string): Promise<{ questions: string[] }> {
  return request(`/notebooks/${notebookId}/suggested-questions`, { method: "POST" });
}

export function generateReport(notebookId: string): Promise<ReportData> {
  return request(`/notebooks/${notebookId}/report`, { method: "POST" });
}

export function generateFlashcards(notebookId: string): Promise<FlashcardsData> {
  return request(`/notebooks/${notebookId}/flashcards`, { method: "POST" });
}

export function generateQuiz(notebookId: string): Promise<QuizData> {
  return request(`/notebooks/${notebookId}/quiz`, { method: "POST" });
}

export function generateMindmap(notebookId: string): Promise<MindmapData> {
  return request(`/notebooks/${notebookId}/mindmap`, { method: "POST" });
}

export function deleteDocument(notebookId: string, documentId: string): Promise<void> {
  return requestVoid(`/notebooks/${notebookId}/documents/${documentId}`, {
    method: "DELETE",
  });
}

export function resetNotebook(notebookId: string): Promise<void> {
  return requestVoid(`/notebooks/${notebookId}/reset`, { method: "POST" });
}

export function deleteNotebook(notebookId: string): Promise<void> {
  return requestVoid(`/notebooks/${notebookId}`, { method: "DELETE" });
}

export function importUrl(notebookId: string, url: string): Promise<DocumentInfo> {
  return request(`/notebooks/${notebookId}/documents/url`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
}

export function askQuestion(notebookId: string, question: string): Promise<ChatResponse> {
  return request(`/notebooks/${notebookId}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
}
