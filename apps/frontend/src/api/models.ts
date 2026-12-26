export type TaskPriority = "low" | "medium" | "high";

export type Task = {
  id: string;
  title: string;
  description: string | null;
  status: "pending" | "completed";
  priority: TaskPriority;
  due_date: string | null;
  created_at: string;
};

export type ReminderRepeat = "daily" | "weekly" | "monthly";

export type Reminder = {
  id: string;
  task_id: string;
  remind_at: string;
  status: "pending" | "processing" | "sent" | "failed" | "cancelled";
  channel: "in_app" | "email" | "whatsapp" | "push" | "telegram";
  repeat: ReminderRepeat | null;
};

export type Note = {
  id: string;
  title: string;
  content: string;
  pinned: boolean;
  updated_at: string;
};

export type AssistantMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  can_undo: boolean;
  undone: boolean;
  created_at: string;
};

export type StoredFile = {
  id: string;
  name: string;
  mime_type: string;
  size: number;
  caption: string | null;
  source: "web" | "telegram";
  created_at: string;
  text_status: "pending" | "ready" | "empty" | "failed" | "unsupported";
  summary: string | null;
};

export type StorageUsage = { used: number; total: number };

const channelLabels: Record<Reminder["channel"], string> = {
  in_app: "En la aplicación",
  email: "Email",
  whatsapp: "WhatsApp",
  push: "Push",
  telegram: "Telegram",
};

export const repeatLabels: Record<ReminderRepeat, string> = {
  daily: "Cada día",
  weekly: "Cada semana",
  monthly: "Cada mes",
};

export function formatChannel(channel: Reminder["channel"]): string {
  return channelLabels[channel] ?? channel;
}
