export interface Store {
  id: string;
  name: string;
  city: string;
  machines: number;
  status: "online" | "offline" | "maintenance";
  occupancy: number;
  revenueToday: number;
  conversationsToday: number;
  openTickets: number;
  lastHeartbeat: string;
}

export interface DashboardKPI {
  occupancyRate: number;
  revenueToday: number;
  revenueTrend: number;
  conversationsToday: number;
  conversationsTrend: number;
  openTickets: number;
}

export interface HourlyData {
  hour: string;
  occupancy: number;
  revenue: number;
}

export interface RevenueBreakdown {
  category: string;
  amount: number;
}

export type PCStatus = "available" | "occupied" | "fault" | "offline";

export interface PC {
  id: string;
  machineId: string;
  seatNo: string;
  status: PCStatus;
  currentUser?: string;
  sessionStart?: string;
  cpu?: number;
  memory?: number;
  ip?: string;
}

export type TicketStatus = "pending" | "in_progress" | "resolved";

export interface FaultTicket {
  id: string;
  machineId: string;
  seatNo: string;
  issue: string;
  reportedAt: string;
  status: TicketStatus;
  assignee?: string;
}

export interface ConversationLog {
  id: string;
  userId: string;
  seatNo: string;
  skill: "billing" | "maintenance" | "game" | "food" | "faq";
  summary: string;
  messageCount: number;
  createdAt: string;
  satisfied?: boolean;
}

export interface MenuItem {
  id: string;
  name: string;
  category: "饮料" | "食品" | "零食";
  price: number;
  isHot: boolean;
  available: boolean;
}

export type ServiceStatus = "healthy" | "degraded" | "down";

export interface ServiceHealth {
  name: string;
  status: ServiceStatus;
  latency?: number;
  detail?: string;
}

export interface KnowledgeItem {
  id: string;
  title: string;
  category: "game" | "faq";
  itemCount: number;
  updatedAt: string;
}

export interface StoreSettings {
  name: string;
  address: string;
  phone: string;
  wifiName: string;
  wifiPassword: string;
  openHours: string;
  normalPrice: number;
  vipPrice: number;
  nightPackage: number;
  nightHours: string;
}

export interface UserAccount {
  id: string;
  name: string;
  role: "platform_admin" | "shop_manager";
  email: string;
  storeId: string | null;
  lastLogin: string;
  status: "active" | "inactive";
}

export type LogLevel = "info" | "warn" | "error";

export interface SystemLog {
  id: string;
  level: LogLevel;
  source: string;
  message: string;
  timestamp: string;
}
