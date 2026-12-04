import type { CartItem } from '../types';

interface CartSidebarProps {
  cart: CartItem[];
  queueLength: number;
  tcpConnected: boolean;
  onUpdateQty: (itemId: string, delta: number) => void;
  onClearCart: () => void;
  onCheckout: () => void;
}

export function CartSidebar({
  cart,
  queueLength,
  tcpConnected,
  onUpdateQty,
  onClearCart,
  onCheckout,
}: CartSidebarProps) {
  const totalCount = cart.reduce((sum, c) => sum + c.qty, 0);
  const totalPrice = cart.reduce((sum, c) => sum + c.item.price * c.qty, 0);
  const prepSum = cart.reduce((sum, c) => sum + c.item.prepSeconds * c.qty, 0);
  const estSeconds = Math.ceil((prepSum + queueLength * 10) / 2);

  return (
    <aside className="cart-box">
      <div className="cart-head">
        <h2>🛒 Корзина {totalCount > 0 ? `(${totalCount})` : ''}</h2>
        {totalCount > 0 && (
          <button type="button" className="text-btn" onClick={onClearCart}>
            Очистить
          </button>
        )}
      </div>

      {cart.length === 0 ? (
        <p className="muted center">Выберите блюда из меню</p>
      ) : (
        <>
          <div className="cart-list">
            {cart.map(({ item, qty }) => (
              <div key={item.id} className="cart-row">
                <div>
                  <div className="cart-name">
                    {item.emoji} {item.name}
                  </div>
                  <div className="muted small">
                    {item.price} ₽ × {qty} = <strong>{item.price * qty} ₽</strong>
                  </div>
                </div>
                <div className="qty-box">
                  <button type="button" onClick={() => onUpdateQty(item.id, -1)}>
                    −
                  </button>
                  <span>{qty}</span>
                  <button type="button" onClick={() => onUpdateQty(item.id, 1)}>
                    +
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="cart-foot">
            <div className="summary-line muted small">
              <span>Примерное время:</span>
              <span>~{estSeconds} сек.</span>
            </div>
            <div className="summary-line total">
              <span>Итого</span>
              <span>{totalPrice} ₽</span>
            </div>
            <button
              type="button"
              className="order-btn"
              onClick={onCheckout}
              disabled={!tcpConnected}
            >
              {tcpConnected ? 'Заказать' : 'Нет связи с TCP-сервером'}
            </button>
          </div>
        </>
      )}
    </aside>
  );
}
