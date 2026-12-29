-- 智客 AI 数据库结构。时间统一存 UTC ISO 8601 字符串，金额统一存“分”。

CREATE TABLE IF NOT EXISTS users (
  id            INTEGER PRIMARY KEY,
  username      TEXT NOT NULL UNIQUE,
  display_name  TEXT NOT NULL,
  role          TEXT NOT NULL CHECK (role IN ('customer', 'agent', 'admin')),
  password_hash TEXT,                       -- 为空表示不可登录（历史样本访客）
  phone         TEXT NOT NULL DEFAULT '',
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_sessions (
  token_hash TEXT PRIMARY KEY,              -- 只存令牌摘要，不存令牌原文
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
  id          INTEGER PRIMARY KEY,
  sku         TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  form        TEXT NOT NULL,                -- 佩戴形态：挂耳 / 入耳 / 头戴 …
  scenes      TEXT NOT NULL DEFAULT '[]',   -- JSON 数组：运动 / 通勤 / 办公 / 游戏 / 日常
  features    TEXT NOT NULL DEFAULT '[]',   -- JSON 数组：防水 / 降噪 / 低延迟 …
  summary     TEXT NOT NULL DEFAULT '',
  price_cents INTEGER NOT NULL CHECK (price_cents > 0),
  stock       INTEGER NOT NULL CHECK (stock >= 0),
  on_sale     INTEGER NOT NULL DEFAULT 1 CHECK (on_sale IN (0, 1)),
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
  id             TEXT PRIMARY KEY,
  user_id        INTEGER NOT NULL REFERENCES users(id),
  product_id     INTEGER NOT NULL REFERENCES products(id),
  product_name   TEXT NOT NULL,             -- 下单时的商品名快照
  quantity       INTEGER NOT NULL DEFAULT 1,
  amount_cents   INTEGER NOT NULL,
  status         TEXT NOT NULL CHECK (status IN ('pending', 'shipping', 'signed', 'canceled')),
  version        INTEGER NOT NULL DEFAULT 1, -- 状态每变一次加一，用于售后提交时的冲突检测
  carrier        TEXT NOT NULL DEFAULT '',
  tracking_no    TEXT NOT NULL DEFAULT '',
  receiver_phone TEXT NOT NULL DEFAULT '',
  created_at     TEXT NOT NULL,
  signed_at      TEXT,
  updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);

CREATE TABLE IF NOT EXISTS shipment_events (
  id          INTEGER PRIMARY KEY,
  order_id    TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  happened_at TEXT NOT NULL,
  location    TEXT NOT NULL,
  description TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_shipment_order ON shipment_events(order_id, happened_at);

CREATE TABLE IF NOT EXISTS conversations (
  id                INTEGER PRIMARY KEY,
  user_id           INTEGER NOT NULL REFERENCES users(id),
  state             TEXT NOT NULL DEFAULT 'bot' CHECK (state IN ('bot', 'waiting', 'human', 'closed')),
  assigned_agent_id INTEGER REFERENCES users(id),
  last_agent_id     INTEGER REFERENCES users(id),
  handed_off        INTEGER NOT NULL DEFAULT 0, -- 只要转过人工就记 1，归还后也不清零
  handoff_reason    TEXT NOT NULL DEFAULT '',
  handoff_brief     TEXT NOT NULL DEFAULT '{}', -- JSON：顾客问题 / 已查到 / 待人工判断
  resolved          INTEGER CHECK (resolved IN (0, 1)), -- 顾客结束会话时的确认，未回答为 NULL
  rating            INTEGER CHECK (rating BETWEEN 1 AND 5),
  context           TEXT NOT NULL DEFAULT '{}', -- JSON：多轮追问的条件记忆
  created_at        TEXT NOT NULL,
  updated_at        TEXT NOT NULL,
  ended_at          TEXT
);
-- 每位顾客同时只有一个进行中的会话
CREATE UNIQUE INDEX IF NOT EXISTS uq_conversation_active ON conversations(user_id) WHERE state <> 'closed';
CREATE INDEX IF NOT EXISTS idx_conversation_state ON conversations(state, updated_at);

CREATE TABLE IF NOT EXISTS messages (
  id              INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  sender          TEXT NOT NULL CHECK (sender IN ('customer', 'bot', 'agent', 'system')),
  sender_name     TEXT NOT NULL DEFAULT '',
  content         TEXT NOT NULL,
  cards           TEXT NOT NULL DEFAULT '[]', -- JSON：商品、物流、引用、工单等结构化卡片
  intent          TEXT NOT NULL DEFAULT '',
  client_msg_id   TEXT,                       -- 顾客端生成，重发时用于去重
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_messages_client ON messages(conversation_id, client_msg_id) WHERE client_msg_id IS NOT NULL;

-- 换货申请：先生成请求编号，顾客确认后才写入工单
CREATE TABLE IF NOT EXISTS exchange_requests (
  request_id      TEXT PRIMARY KEY,
  user_id         INTEGER NOT NULL REFERENCES users(id),
  conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL,
  order_id        TEXT NOT NULL REFERENCES orders(id),
  order_version   INTEGER NOT NULL,
  policy_doc_id   INTEGER NOT NULL,
  reason          TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('awaiting_confirm', 'processing', 'submitted', 'canceled', 'conflict', 'expired')),
  status_note     TEXT NOT NULL DEFAULT '',
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  expires_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exchange_order ON exchange_requests(order_id, status);

CREATE TABLE IF NOT EXISTS tickets (
  id              INTEGER PRIMARY KEY,
  ticket_no       TEXT NOT NULL UNIQUE,
  request_id      TEXT NOT NULL UNIQUE,     -- 幂等键：同一请求只会有一张工单
  kind            TEXT NOT NULL DEFAULT 'exchange',
  user_id         INTEGER NOT NULL REFERENCES users(id),
  order_id        TEXT NOT NULL REFERENCES orders(id),
  conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL,
  reason          TEXT NOT NULL,
  policy_ref      TEXT NOT NULL DEFAULT '',
  status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'done', 'closed')),
  close_reason    TEXT NOT NULL DEFAULT '',
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);
-- 同一订单同时只允许一张未结换货工单，数据库层兜底
CREATE UNIQUE INDEX IF NOT EXISTS uq_ticket_open_order ON tickets(order_id, kind) WHERE status IN ('pending', 'processing');

CREATE TABLE IF NOT EXISTS ticket_events (
  id            INTEGER PRIMARY KEY,
  ticket_id     INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
  from_status   TEXT NOT NULL DEFAULT '',
  to_status     TEXT NOT NULL,
  operator_id   INTEGER,
  operator_name TEXT NOT NULL,
  note          TEXT NOT NULL DEFAULT '',
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_documents (
  id             INTEGER PRIMARY KEY,
  name           TEXT NOT NULL,
  version        TEXT NOT NULL,
  doc_type       TEXT NOT NULL CHECK (doc_type IN ('after_sales', 'logistics', 'warranty', 'faq', 'other')),
  file_name      TEXT NOT NULL,
  file_ext       TEXT NOT NULL,
  file_size      INTEGER NOT NULL DEFAULT 0,
  parse_status   TEXT NOT NULL CHECK (parse_status IN ('parsed', 'failed')),
  parse_error    TEXT NOT NULL DEFAULT '',
  publish_status TEXT NOT NULL DEFAULT 'draft' CHECK (publish_status IN ('draft', 'published', 'disabled')),
  rules          TEXT NOT NULL DEFAULT '{}', -- JSON：从售后政策识别出的可执行规则
  effective_from TEXT,                       -- 北京时间日期，含当日
  effective_to   TEXT,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_chunks (
  id      INTEGER PRIMARY KEY,
  doc_id  INTEGER NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
  seq     INTEGER NOT NULL,                  -- 段落号，对外引用用它
  heading TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON kb_chunks(doc_id, seq);

CREATE TABLE IF NOT EXISTS settings (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,                  -- JSON
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tool_logs (
  id              INTEGER PRIMARY KEY,
  request_id      TEXT NOT NULL,
  conversation_id INTEGER,
  mode            TEXT NOT NULL,
  tool            TEXT NOT NULL,
  duration_ms     INTEGER NOT NULL,
  success         INTEGER NOT NULL CHECK (success IN (0, 1)),
  detail          TEXT NOT NULL DEFAULT '',  -- 已脱敏
  usage           TEXT,                      -- JSON，模型返回用量时才有
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_time ON tool_logs(created_at);

CREATE TABLE IF NOT EXISTS daily_reports (
  report_date  TEXT PRIMARY KEY,             -- 同一日期只保留一份
  content      TEXT NOT NULL,                -- JSON
  source       TEXT NOT NULL,                -- seed / manual / n8n
  revision     INTEGER NOT NULL DEFAULT 1,
  generated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS report_runs (
  id          INTEGER PRIMARY KEY,
  report_date TEXT NOT NULL,
  source      TEXT NOT NULL,
  success     INTEGER NOT NULL CHECK (success IN (0, 1)),
  error       TEXT NOT NULL DEFAULT '',
  started_at  TEXT NOT NULL,
  duration_ms INTEGER NOT NULL DEFAULT 0
);
