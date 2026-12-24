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

export type Reminder = {
  id: string;
  task_id: string;
  remind_at: string;
  status: "pending" | "processing" | "sent" | "failed" | "cancelled";
  channel: "in_app" | "email" | "whatsapp" | "push" | "telegram";
};

export type Note = {
  id: string;
  title: string;
  content: string;
  pinned: boolean;
  updated_at: string;
};

const channelLabels: Record<Reminder["channel"], string> = {
  in_app: "En la aplicación",
  email: "Email",
  whatsapp: "WhatsApp",
  push: "Push",
  telegram: "Telegram",
};

export function formatChannel(channel: Reminder["channel"]): string {
  return channelLabels[channel] ?? channel;
}
