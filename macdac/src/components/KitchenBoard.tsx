import type { KitchenState } from '../types';

interface KitchenBoardProps {
  kitchenState: KitchenState;
}

export function KitchenBoard({ kitchenState }: KitchenBoardProps) {
  const preparingOrders = kitchenState.orders.filter((o) => o.status !== 'ready');
  const readyOrders = kitchenState.orders.filter((o) => o.status === 'ready');

  return (
    <section className="board-cols">
      <div className="board-col dark">
        <h3>Готовятся ({preparingOrders.length})</h3>
        {preparingOrders.length === 0 ? (
          <p className="board-empty">Нет заказов в работе</p>
        ) : (
          preparingOrders.map((order) => (
            <div key={order.orderId} className="ticket">
              <div className="ticket-row">
                <strong className="num">#{order.orderNumber}</strong>
                <span>
                  {order.completedUnits} / {order.totalUnits} готово
                </span>
              </div>
              <div className="ticket-list">
                {order.items.map((i) => `${i.name} ×${i.qty}`).join(', ')}
              </div>
            </div>
          ))
        )}
      </div>

      <div className="board-col green">
        <h3>Готово к выдаче ({readyOrders.length})</h3>
        {readyOrders.length === 0 ? (
          <p className="board-empty">Готовые заказы появятся здесь</p>
        ) : (
          <div className="ready-nums">
            {readyOrders.map((order) => (
              <div key={order.orderId} className="ready-pill">
                <strong>#{order.orderNumber}</strong>
                <span>{order.totalUnits} поз.</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
