export type Role = "hr" | "candidate" | "admin";
export type Mode = "mock" | "live";
export type ProcessingStatus =
  | "queued"
  | "running"
  | "failed"
  | "pending_hr"
  | "not_started"
  | "legacy"
  | "approved"
  | "rejected";
export interface HRReview {
  id: string;
  evaluation_id: string;
  author_id: string;
  decision: "approved" | "rejected";
  approved_text: string | null;
  created_at: string;
}
export interface AIUsageEntry {
  id: string;
  task_title: string;
  recommendation: string;
  approved_at: string;
  mode: Mode | null;
}

export interface Principal {
  id: string;
  role: Role;
  full_name: string;
}
export interface Assessment {
  id: string;
  title: string;
  description: string | null;
  status: string;
}
export interface Criterion {
  id: string;
  text: string;
  weight: number;
}
export interface CriterionInput {
  text: string;
  weight: number;
}
export interface DraftTask {
  title: string;
  brief: string;
  mode: Mode;
  criteria?: Criterion[];
  reference?: string;
  clarification?: string;
}
export interface PublishTaskInput {
  assessment_id: string;
  title: string;
  brief: string;
  criteria: CriterionInput[];
  reference: string;
}
export interface PublishedTask extends Omit<PublishTaskInput, "criteria"> {
  assessment_task_id: string;
  task_id: string;
  version: string;
  criteria: Criterion[];
}
export interface CandidateTask {
  assessment_task_id: string;
  title: string;
  brief: string;
}
export interface ProcessingError {
  code: string;
  message: string;
  stage: string;
}
export interface Submission {
  step: number;
  id: string;
  assessment_task_id: string;
  prompt: string | null;
  answer: string | null;
  status: string;
  processing_status: ProcessingStatus;
  stage: string | null;
  mode: Mode | null;
  attempt: number;
  timings_ms: Record<string, number>;
  error: ProcessingError | null;
  started_at: string | null;
  submitted_at: string | null;
}
export interface HRSubmissionSummary {
  candidate_id: string;
  step: number;
  id: string;
  assessment_task_id: string;
  candidate_name: string;
  task_title: string;
  processing_status: ProcessingStatus;
  mode: Mode | null;
  started_at: string | null;
  submitted_at: string | null;
}
export interface PromptFeature {
  fragment: string | null;
  explanation: string;
}
export type PromptFeatureKey = "task" | "role" | "context" | "constraints" | "format";
export interface PromptAnalysis {
  quality?: {
    raw: number;
    maximum: number;
    percent: number;
    items: Record<string, { score: number; reason: string }>;
  } | null;
  mode: Mode;
  features: Record<PromptFeatureKey, PromptFeature>;
}
export interface Evaluation {
  id: string;
  scores: { items?: Record<string, number>; raw_score?: number; max_score?: number };
  total_score: number;
  feedback: string;
  evidence: {
    tool_result?: {
      name: string;
      facts: {
        words?: number;
        pipe_rows_including_header?: number;
        columns_per_row?: number[];
        empty_cells?: number;
      };
    };
    criteria?: Record<string, string>;
    reference_comparison?: string;
  };
  recommendations: {
    status?: string;
    summary?: string;
    draft?: { criterion_id: string; criterion: string; suggestion: string; reason: string }[];
  };
  model_name: string | null;
  rubric_version: string;
  created_at: string;
}
export interface HRReport extends Submission {
  review: HRReview | null;
  candidate_id: string;
  candidate_name: string;
  task_title: string;
  rubric: {
    task_id: string;
    version: string;
    brief: string;
    criteria: Criterion[];
    reference: string;
  } | null;
  prompt_analysis: PromptAnalysis | null;
  evaluation: Evaluation | null;
  interactions: {
    role: string;
    content: string;
    sequence_number: number;
    metadata: Record<string, unknown> | null;
  }[];
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status = 0,
    public readonly submission?: Submission,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function authorizationFor(email: string, password: string): string {
  if (!/^[\x00-\x7f]+$/.test(`${email}:${password}`)) {
    throw new ApiError("Введите почту и пароль в английской раскладке.");
  }
  return `Basic ${btoa(`${email.trim()}:${password}`)}`;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSubmission(value: unknown): value is Submission {
  return (
    isObject(value) &&
    typeof value.id === "string" &&
    typeof value.assessment_task_id === "string" &&
    typeof value.processing_status === "string" &&
    (typeof value.prompt === "string" || value.prompt === null) &&
    (typeof value.answer === "string" || value.answer === null) &&
    typeof value.status === "string" &&
    isObject(value.timings_ms)
  );
}

const statusMessages: Record<number, string> = {
  401: "Неверные учётные данные. Проверьте адрес электронной почты и пароль.",
  403: "Для этого действия у вашей учётной записи нет прав.",
  404: "Запись не найдена или недоступна.",
  409: "Запрос конфликтует с сохранёнными данными.",
  422: "Проверьте заполнение полей.",
  502: "Сервер не смог завершить обработку. Повторите запрос позже.",
  503: "Сервис временно недоступен. Попробуйте позже.",
  504: "Сервер не дождался ответа модели. Повторите запрос.",
};

async function request<T>(
  path: string,
  authorization?: string,
  options: { body?: object; signal?: AbortSignal; method?: "DELETE" } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (authorization) headers.Authorization = authorization;
  if (options.body) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(`${baseUrl}/api${path}`, {
      method: options.method ?? (options.body ? "POST" : "GET"),
      headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
      // Only the explicit Authorization header is used. Do not involve browser-managed credentials.
      credentials: "omit",
      cache: "no-store",
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError("Нет связи с сервером. Проверьте подключение и повторите запрос.");
  }

  let data: unknown;
  try {
    data = await response.json();
  } catch {
    if (options.signal?.aborted) throw new DOMException("Запрос отменён", "AbortError");
    throw new ApiError(
      response.ok
        ? "Сервер вернул некорректный ответ."
        : statusMessages[response.status] || "Сервер временно недоступен.",
      response.status,
    );
  }

  if (!response.ok) {
    const submission = isSubmission(data) ? data : undefined;
    const detail = isObject(data) && typeof data.detail === "string" ? data.detail : undefined;
    if (response.status === 404 && detail === "Not Found") {
      throw new ApiError(
        options.method === "DELETE" && path.startsWith("/hr/library/")
          ? "Удаление из банка недоступно. Перезапустите сервер SkillAI после обновления."
          : "Запрошенная страница или действие недоступны.",
        response.status,
      );
    }
    const message =
      submission?.error?.message ||
      (response.status === 401 ? statusMessages[401] : undefined) ||
      (response.status < 500 ? detail : undefined) ||
      statusMessages[response.status] ||
      "Сервер не смог выполнить запрос.";
    throw new ApiError(message, response.status, submission);
  }
  if (!isObject(data) && !Array.isArray(data)) {
    throw new ApiError("Сервер вернул некорректный ответ.", response.status);
  }
  return data as T;
}

function verifiedSubmission(value: unknown): Submission {
  if (!isSubmission(value))
    throw new ApiError("Сервер вернул неполные данные о сдаче. Проверьте её состояние перед повтором.");
  return value;
}

async function requestList<T>(path: string, auth: string, signal?: AbortSignal): Promise<T[]> {
  const result = await request<unknown>(path, auth, { signal });
  if (!Array.isArray(result) || result.some((item) => !isObject(item)))
    throw new ApiError("Сервер вернул некорректный список.");
  return result as T[];
}

export interface Account {
  email: string;
  full_name: string;
  password: string;
}
export interface Person extends Principal {
  blocked: boolean;
  email: string;
  created_at: string;
}
export interface Invitation {
  id: string;
  email: string;
  state: "joined" | "expired" | "waiting";
}
export interface Rate {
  ok: number;
  n: number;
  pct: number | null;
}
export interface Benchmark {
  mode: Mode;
  suite?: string;
  run_id: string;
  created_at: string;
  task_success: Rate;
  task_success_by_category?: Record<string, Rate>;
  tool_calling: Rate;
  tool_recall: Rate;
  argument_accuracy_given_correct_name: Rate;
  negative_cases_passed: Rate;
  exact_calls_per_valid_task: Rate;
  latency_all_valid_inputs: { p50_ms: number | null; p95_ms: number | null; n: number };
  tokens: { input: number | null; output: number | null; cached: number | null };
  cases: {
    id: string;
    status: string;
    passed: boolean;
    negative: boolean;
    tools?: string[];
    planned_tools?: string[];
    calls: number;
    expected: number;
    ms: number | null;
  }[];
}
export interface Sample {
  id: string;
  title: string;
  mode: Mode;
  brief: string;
  reference: string;
  answer: string;
  version: string;
  criteria: Criterion[];
  expert?: { percent: number; scores: Record<string, number> };
  model?: Record<string, number>;
  model_percent?: number;
}
export interface Skill {
  step: number;
  assignment: string;
  id: string;
  title: string;
  mode: Mode;
  status: ProcessingStatus;
  date: string | null;
  answer: number;
  prompt: number | null;
  axes: Record<string, number> | null;
}
export interface Template extends PublishedTask {
  session: string;
}
export interface SessionRules {
  vacancy: string | null;
  minutes: number | null;
  max_steps: number;
  deadline: string | null;
}
export interface TimeWindow {
  id: string;
  assignments: string[];
  title: string;
  minutes: number | null;
  max_steps: number;
  needs_start: boolean;
  end: string | null;
}
export interface Work {
  id: string;
  assignment: string;
  title: string;
  step: number;
  status: ProcessingStatus;
  mode: Mode | null;
  prompt: number | null;
  answer: number | null;
}
export interface Participant {
  id: string;
  name: string;
  started: boolean;
  works: Work[];
}
export interface Group extends Assessment, SessionRules {
  archived: boolean;
  invited: number;
  participants: Participant[];
  assignments: string[];
}
export interface EventRow {
  id: string;
  actor: string;
  event: string;
  target: string;
  date: string;
}
export const api = {
  schedule: (auth: string, signal: AbortSignal) =>
    request<{ now: string; windows: TimeWindow[] }>("/schedule", auth, { signal }),
  start: (auth: string, id: string) => request("/schedule/" + id + "/start", auth, { body: {} }),
  analytics: (auth: string, signal: AbortSignal) => requestList<Group>("/hr/analytics", auth, signal),
  close: (auth: string, id: string) => request("/hr/assessments/" + id + "/close", auth, { body: {} }),
  removeSession: (auth: string, id: string) =>
    request<{ removed: boolean }>("/hr/assessments/" + encodeURIComponent(id), auth, { method: "DELETE" }),
  manage: (auth: string, id: string, action: string) =>
    request<{ code?: string }>("/admin/users/" + id + "/action", auth, { body: { action } }),
  recover: (body: { email: string; code: string; password: string }) =>
    request("/auth/recover", undefined, { body }),
  activity: (auth: string, signal: AbortSignal) => requestList<EventRow>("/admin/activity", auth, signal),
  library: (auth: string, signal: AbortSignal) =>
    request<{ items: Template[]; skipped: number }>("/hr/library", auth, { signal }),
  removeTemplate: (auth: string, id: string) =>
    request<{ removed: boolean }>("/hr/library/" + encodeURIComponent(id), auth, { method: "DELETE" }),
  skills: (auth: string, id: string, signal: AbortSignal) =>
    requestList<Skill>("/hr/submissions/" + encodeURIComponent(id) + "/skills", auth, signal),
  samples: (auth: string, signal: AbortSignal) => requestList<Sample>("/hr/calibration", auth, signal),
  compare: (auth: string, id: string, scores: Record<string, number>) =>
    request<Sample>("/hr/calibration/" + id, auth, { body: { scores } }),
  mode: (signal: AbortSignal) => request<{ mode: Mode }>("/mode", undefined, { signal }),
  register: (body: Account) => request<Person>("/auth/register", undefined, { body }),
  createHR: (auth: string, body: Account) => request<Person>("/admin/hr", auth, { body }),
  users: (auth: string, signal: AbortSignal) => requestList<Person>("/admin/users", auth, signal),
  newSession: (auth: string, title: string, rules: SessionRules) =>
    request<Assessment>("/hr/assessments", auth, { body: { title, ...rules } }),
  invite: (auth: string, id: string, email: string) =>
    request<{ code: string }>("/hr/assessments/" + id + "/invitations", auth, { body: { email } }),
  roster: (auth: string, id: string, signal: AbortSignal) =>
    requestList<Invitation>("/hr/assessments/" + id + "/invitations", auth, signal),
  join: (auth: string, code: string) =>
    request<{ title: string }>("/invitations/accept", auth, { body: { code } }),
  benchmarks: (auth: string, signal: AbortSignal) => requestList<Benchmark>("/benchmarks", auth, signal),
  health: async (signal?: AbortSignal) => {
    const result = await request<{ status: string }>("/health", undefined, { signal });
    if (result.status !== "ok") throw new ApiError("Сервер не подтвердил готовность.");
    return result;
  },
  me: async (auth: string, signal?: AbortSignal) => {
    const result = await request<Principal>("/auth/me", auth, { signal });
    if (!result.id || !result.full_name || !["hr", "candidate", "admin"].includes(result.role))
      throw new ApiError("Сервер вернул некорректную учётную запись.");
    return result;
  },
  assessments: (auth: string, signal?: AbortSignal) =>
    requestList<Assessment>("/hr/assessments", auth, signal),
  draft: (auth: string, body: { title: string; brief: string }) =>
    request<DraftTask>("/hr/tasks/draft", auth, { body }),
  publish: async (auth: string, body: PublishTaskInput) => {
    const result = await request<PublishedTask>("/hr/tasks", auth, { body });
    if (!result.assessment_task_id || !result.task_id || !result.version || !Array.isArray(result.criteria)) {
      throw new ApiError(
        "Не удалось подтвердить публикацию. Проверьте список заданий кандидата перед повтором.",
      );
    }
    return result;
  },
  tasks: (auth: string, signal?: AbortSignal) => requestList<CandidateTask>("/tasks", auth, signal),
  submissions: (auth: string, signal?: AbortSignal) => requestList<Submission>("/submissions", auth, signal),
  submit: async (auth: string, body: { assessment_task_id: string; prompt: string; step: number }) =>
    verifiedSubmission(await request<unknown>("/submissions", auth, { body })),
  submission: async (auth: string, id: string, signal?: AbortSignal) =>
    verifiedSubmission(await request<unknown>(`/submissions/${encodeURIComponent(id)}`, auth, { signal })),
  reports: (auth: string, signal?: AbortSignal) =>
    requestList<HRSubmissionSummary>("/hr/submissions", auth, signal),
  report: (auth: string, id: string, signal?: AbortSignal) =>
    request<HRReport>(`/hr/submissions/${encodeURIComponent(id)}/report`, auth, { signal }),
  removeReport: (auth: string, id: string) =>
    request<{ removed: boolean }>(`/hr/submissions/${encodeURIComponent(id)}/report`, auth, { method: "DELETE" }),
  review: (auth: string, id: string, decision: HRReview["decision"], approved_text: string | null) =>
    request<HRReview>(`/hr/submissions/${encodeURIComponent(id)}/review`, auth, {
      body: { decision, approved_text },
    }),
  aiUsage: (auth: string, signal?: AbortSignal) =>
    requestList<AIUsageEntry>("/profile/ai-usage", auth, signal),
};

export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : "Не удалось выполнить действие. Повторите запрос.";
}
