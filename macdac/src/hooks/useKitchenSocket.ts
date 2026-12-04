import { useCallback, useEffect, useRef, useState } from 'react';
import type { CartItem, KitchenState } from '../types';

const WS_URL = 'ws://127.0.0.1:8765';

const EMPTY_STATE: KitchenState = {
  cooks: [
    {
      cookId: 1,
      name: 'Повар #1 (Гриль)',
      status: 'idle',
      orderNumber: null,
      itemName: null,
      unitIndex: 0,
      totalUnits: 0,
      startedAt: null,
      prepSeconds: 0,
    },
    {
      cookId: 2,
      name: 'Повар #2 (Сборка)',
      status: 'idle',
      orderNumber: null,
      itemName: null,
      unitIndex: 0,
      totalUnits: 0,
      startedAt: null,
      prepSeconds: 0,
    },
  ],
  queueLength: 0,
  orders: [],
};

export function useKitchenSocket() {
  const wsRef = useRef<WebSocket | null>(null);
  const [tcpConnected, setTcpConnected] = useState(false);
  const [kitchenState, setKitchenState] = useState<KitchenState>(EMPTY_STATE);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  useEffect(() => {
    let closed = false;
    let retryTimer: number | undefined;

    const connect = () => {
      if (closed) return;
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!closed) ws.send(JSON.stringify({ type: 'get_state' }));
      };

      ws.onmessage = (event) => {
        if (closed) return;
        try {
          const data = JSON.parse(String(event.data));
          if (data.event === 'bridge_status') {
            setTcpConnected(Boolean(data.tcpConnected));
          } else if (data.event === 'kitchen_state') {
            setKitchenState({
              cooks: data.cooks || EMPTY_STATE.cooks,
              queueLength: Number(data.queueLength || 0),
              orders: data.orders || [],
            });
          } else if (data.event === 'order_accepted') {
            setStatusMessage(`Заказ #${data.orderNumber} принят в очередь!`);
          } else if (data.event === 'order_ready') {
            setStatusMessage(`Заказ #${data.orderNumber} готов к выдаче!`);
          } else if (data.event === 'error') {
            setStatusMessage(String(data.message || 'Ошибка кухни'));
          }
        } catch {
          // ignore non-JSON messages
        }
      };

      ws.onclose = () => {
        if (closed) return;
        setTcpConnected(false);
        retryTimer = window.setTimeout(connect, 2000);
      };

      ws.onerror = () => ws.close();
    };

    connect();

    return () => {
      closed = true;
      if (retryTimer) clearTimeout(retryTimer);
      wsRef.current?.close();
    };
  }, []);

  const submitOrder = useCallback(
    (cartItems: CartItem[]): boolean => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN || !tcpConnected) {
        setStatusMessage('TCP-сервер кухни не подключён');
        return false;
      }

      wsRef.current.send(
        JSON.stringify({
          type: 'order',
          orderId: `ord-${Date.now()}`,
          items: cartItems.map(({ item, qty }) => ({
            name: item.name,
            qty,
            category: item.category,
            price: item.price,
            prepSeconds: item.prepSeconds,
          })),
        })
      );
      return true;
    },
    [tcpConnected]
  );

  return {
    tcpConnected,
    kitchenState,
    statusMessage,
    clearStatusMessage: () => setStatusMessage(null),
    submitOrder,
  };
}
