/**
 * API 客户端 — 统一调用后端 mock API 服务
 *
 * 各服务默认地址（可通过 .env 覆盖）：
 *   VITE_BILLING_API   = http://localhost:8001
 *   VITE_MAINTENANCE_API = http://localhost:8002
 *   VITE_MENU_API      = http://localhost:8003
 *   VITE_MEMORY_API    = http://localhost:8004
 *   VITE_AGENT_URL     = http://localhost:8005
 */

const BILLING = import.meta.env.VITE_BILLING_API ?? "http://localhost:8001";
const MAINTENANCE = import.meta.env.VITE_MAINTENANCE_API ?? "http://localhost:8002";
const MENU = import.meta.env.VITE_MENU_API ?? "http://localhost:8003";
const MEMORY = import.meta.env.VITE_MEMORY_API ?? "http://localhost:8004";

async function get<T = any>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`GET ${url} → ${res.status}`);
  return res.json();
}

async function post<T = any>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`POST ${url} → ${res.status}`);
  return res.json();
}

// ─── Billing API (8001) ───────────────────────────

export async function getBalance(cardId: string) {
  return get<{
    summary: string;
    total_balance: number;
    cash_balance: number;
    reward_balance: number;
    estimated_remaining_hours: number;
    card_id: string;
  }>(`${BILLING}/api/balance/${cardId}`);
}

export async function getConsumeRecords(cardId: string, days = 7, limit = 20) {
  return get<{
    summary: string;
    records: { time: string; item: string; amount: number; category: string }[];
    total_amount: number;
    total_count: number;
  }>(`${BILLING}/api/consume/${cardId}?days=${days}&limit=${limit}`);
}

export async function getSession(machineId: string) {
  return get<{
    summary: string;
    machine_id: string;
    status: string;
    card_id: string | null;
    username?: string;
    login_time?: string;
    zone?: string;
    duration_minutes?: number;
    hourly_rate?: number;
  }>(`${BILLING}/api/session/${machineId}`);
}

export async function getPackages(cardId = "default") {
  return get<{
    summary: string;
    packages: { name: string; price: number; unit: string; zone: string; description?: string }[];
  }>(`${BILLING}/api/package/${cardId}`);
}

// ─── Maintenance API (8002) ───────────────────────

export async function getMachineStatus(machineId: string) {
  return get<{
    summary: string;
    machine_id: string;
    status: string;
    ip: string;
    cpu: string;
    memory: string;
  }>(`${MAINTENANCE}/api/machine/${machineId}`);
}

export async function reportFault(machineId: string, reason: string) {
  return post<{
    summary: string;
    success: boolean;
    ticket_id: string;
    message: string;
  }>(`${MAINTENANCE}/api/machine/${machineId}/report?reason=${encodeURIComponent(reason)}`);
}

export async function restartMachine(machineId: string) {
  return post<{
    summary: string;
    success: boolean;
    message: string;
  }>(`${MAINTENANCE}/api/machine/${machineId}/restart`);
}

// ─── Menu API (8003) ──────────────────────────────

export async function getMenuList(category = "all") {
  return get<{
    summary: string;
    products: { id: number; name: string; price: number; category: string; hot: boolean }[];
  }>(`${MENU}/api/menu/list/${category}`);
}

export async function getHotProducts(category = "all") {
  return get<{
    summary: string;
    products: { id: number; name: string; price: number; category: string; hot: boolean }[];
  }>(`${MENU}/api/menu/hot/${category}`);
}

// ─── Memory API (8004) ────────────────────────────

export async function getUserMemory(userId: string, days = 30, limit = 10) {
  return get<{
    summary: string;
    user_id: string;
    profile: any;
    recent_actions: any[];
    conversation_summaries: any[];
    is_new_user: boolean;
  }>(`${MEMORY}/api/memory/${userId}?days=${days}&limit=${limit}`);
}

// ─── Health Checks ────────────────────────────────

export async function checkHealth(service: "billing" | "maintenance" | "menu" | "memory") {
  const urls: Record<string, string> = {
    billing: `${BILLING}/health`,
    maintenance: `${MAINTENANCE}/health`,
    menu: `${MENU}/health`,
    memory: `${MEMORY}/health`,
  };
  return get<{ status: string; service: string }>(urls[service]);
}

// ─── Aggregation helpers (for dashboard) ──────────

/** 批量查询机器会话，返回在线/离线计数 */
export async function getOccupancyStats(machineIds: string[]) {
  const results = await Promise.allSettled(machineIds.map((id) => getSession(id)));
  let online = 0;
  let total = 0;
  for (const r of results) {
    total++;
    if (r.status === "fulfilled" && r.value.status === "online") online++;
  }
  return { online, total, rate: total > 0 ? Math.round((online / total) * 100) : 0 };
}

/** 批量查询机器状态 */
export async function getAllMachineStatuses(machineIds: string[]) {
  const results = await Promise.allSettled(machineIds.map((id) => getMachineStatus(id)));
  return results.map((r, i) => ({
    machineId: machineIds[i],
    ...(r.status === "fulfilled" ? r.value : { status: "unknown", summary: "查询失败" }),
  }));
}

/** 汇总消费记录（多卡汇总） */
export async function getRevenueStats(cardIds: string[], days = 1) {
  let internetFee = 0;
  let foodFee = 0;
  let otherFee = 0;
  let totalRecords = 0;

  const results = await Promise.allSettled(
    cardIds.map((id) => getConsumeRecords(id, days, 50))
  );

  for (const r of results) {
    if (r.status !== "fulfilled") continue;
    for (const rec of r.value.records) {
      totalRecords++;
      if (rec.category === "上网") internetFee += rec.amount;
      else if (rec.category === "餐饮") foodFee += rec.amount;
      else otherFee += rec.amount;
    }
  }

  return {
    total: internetFee + foodFee + otherFee,
    internetFee,
    foodFee,
    otherFee,
    totalRecords,
  };
}
