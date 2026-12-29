export type Role = 'customer' | 'agent' | 'admin'
export interface User { username: string; display_name: string; role: Role }
export interface DemoAccount { username: string; label: string; note: string; role: Role }
export interface Meta { version: string; mode: 'offline' | 'live'; mode_label: string; demo_accounts: DemoAccount[]; store: string }

export interface ProductCard { id: number; sku: string; name: string; form: string; scenes: string[]; features: string[]; summary: string; price_cents: number; stock: number }
export interface Product extends ProductCard { on_sale: boolean; updated_at: string }
export interface ShipmentEvent { happened_at: string; location: string; description: string }
export interface Order {
  id: string; product_name: string; quantity: number; amount_cents: number; status: string; status_label: string; carrier: string
  created_at: string; signed_at: string | null; updated_at: string; events?: ShipmentEvent[]
}
export interface AdminOrder extends Order { customer_name: string; ticket_no: string | null; tracking_no: string; events: ShipmentEvent[] }
export interface Citation { doc_id: number; name: string; version: string; seq: number; heading: string; content: string }
export interface TicketEvent { from_status: string; to_status: string; to_label: string; operator_name: string; note: string; created_at: string }
export type TicketStatus = 'pending' | 'processing' | 'done' | 'closed'
export interface Ticket {
  ticket_no: string; order_id: string; product_name: string; reason: string; status: TicketStatus; status_label: string; close_reason: string
  created_at: string; updated_at: string; events: TicketEvent[]
}
export interface StaffTicket extends Ticket { customer_name: string; conversation_id: number | null; policy_ref: string; next: TicketStatus[] }
export interface ExchangeRequest { request_id: string; status: 'awaiting_confirm' | 'processing' | 'submitted' | 'canceled' | 'conflict' | 'expired'; status_note: string; ticket_no: string | null; expires_at: string }

export interface ExchangeConfirmCard { type: 'exchange_confirm'; request_id: string; order_id: string; product_name: string; reason: string; signed_at: string; signed_days: number; exchange_days: number; policy_ref: string }
export type Card =
  | { type: 'products'; items: ProductCard[] }
  | { type: 'order_picker'; purpose: 'logistics' | 'exchange'; orders: Order[] }
  | { type: 'logistics'; order: Order }
  | { type: 'citations'; items: Citation[] }
  | { type: 'exchange_form'; order_id: string; product_name: string }
  | ExchangeConfirmCard
  | { type: 'ticket'; ticket_no: string }
  | { type: 'handoff_offer'; reason: string; needs: string }
  | { type: 'quick_replies'; items: string[] }
  | { type: 'close_offer' }

export interface Message { id: number; sender: 'customer' | 'bot' | 'agent' | 'system'; sender_name: string; content: string; cards: Card[]; intent: string; created_at: string }
export interface Conversation {
  id: number; state: 'bot' | 'waiting' | 'human' | 'closed'; state_label: string; handed_off: number; handoff_reason: string; agent_name: string
  resolved: number | null; rating: number | null; created_at: string; updated_at: string; ended_at: string | null
}
export interface Live { tickets: Record<string, Ticket>; requests: Record<string, ExchangeRequest> }
export interface ChatState extends Live { conversation: Conversation | null; messages: Message[] }
export interface DeskItem extends Conversation { customer_name: string; last_message: string | null; last_sender: string | null }
export interface DeskDetail extends Live {
  conversation: Conversation & { customer_name: string; brief: { question?: string; facts?: string[]; needs?: string } }
  messages: Message[]; orders?: Order[]
}

export interface DayStats { date: string; visitors: number; conversations: number; handoffs: number; ended: number; ai_resolved: number; resolution_rate: number | null; rating_count: number; rating_avg: number | null }
export interface Dashboard { summary: DayStats; open_tickets: number; trend: DayStats[] }
export interface KbDoc {
  id: number; name: string; version: string; doc_type: string; doc_type_label: string; file_name: string; file_size: number; parse_status: 'parsed' | 'failed'; parse_error: string
  publish_status: 'draft' | 'published' | 'disabled'; rules: { exchange_days?: number; exchange_seq?: number; conflict?: number[] }; effective_from: string | null; effective_to: string | null
  in_effect: boolean; expired: boolean; upcoming: boolean; updated_at: string; chunk_count?: number; chunks?: { seq: number; heading: string; content: string }[]
}
export interface AgentConfig {
  mode: 'offline' | 'live'; base_url: string; model: string; system_prompt: string; tools: string[]; policy_provider: 'local' | 'dify'
  available_tools: { name: string; label: string }[]; api_key_configured: boolean; allowed_hosts: string[]; dify: { base_url: string; api_key_configured: boolean }
}
export interface ToolLog { id: number; request_id: string; conversation_id: number | null; mode: string; tool: string; duration_ms: number; success: boolean; detail: string; usage: Record<string, unknown> | null; created_at: string }
export interface ReportContent {
  date: string; stats: Omit<DayStats, 'date' | 'rating_count' | 'rating_avg'>
  top_questions: { topic: string; count: number; examples: string[]; conversation_ids: number[] }[]
  complaints: { conversation_id: number; reason: string; excerpt: string }[]
  open_tickets: { ticket_no: string; order_id: string; status_label: string; reason: string; conversation_id: number | null; created_at: string }[]
}
export interface Report { report_date: string; source: string; revision: number; generated_at: string; content: ReportContent }
export interface ReportList {
  yesterday: string
  reports: { report_date: string; source: string; revision: number; generated_at: string; stats: ReportContent['stats'] }[]
  runs: { id: number; report_date: string; source: string; success: number; error: string; started_at: string; duration_ms: number }[]
}
