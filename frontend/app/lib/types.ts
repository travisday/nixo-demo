export type Category =
  | "bug"
  | "feature_request"
  | "support_question"
  | "general_question";

export interface Message {
  id: string;
  group_key: string;
  slack_ts: string;
  slack_channel: string;
  channel_name: string | null;
  slack_user_id: string | null;
  user_name: string | null;
  text: string;
  created_at: string;
}

export interface Ticket {
  group_key: string;
  title: string;
  category: Category;
  created_at: string;
  updated_at: string;
  messages: Message[];
}

export interface StreamEvent {
  ticket: Ticket;
  message: Message;
}

