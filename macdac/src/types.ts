export type CategoryId = 'all' | 'burgers' | 'snacks' | 'drinks' | 'desserts';

export interface MenuItem {
  id: string;
  name: string;
  emoji: string;
  category: Exclude<CategoryId, 'all'>;
  price: number;
  prepSeconds: number;
  description: string;
}

export interface CartItem {
  item: MenuItem;
  qty: number;
}

export interface CookState {
  cookId: number;
  name: string;
  status: 'idle' | 'cooking';
  orderNumber: number | null;
  itemName: string | null;
  unitIndex: number;
  totalUnits: number;
  startedAt: number | null;
  prepSeconds: number;
}

export interface OrderRecord {
  orderId: string;
  orderNumber: number;
  items: { name: string; qty: number }[];
  totalUnits: number;
  completedUnits: number;
  status: 'queued' | 'cooking' | 'ready';
}

export interface KitchenState {
  cooks: CookState[];
  queueLength: number;
  orders: OrderRecord[];
}
