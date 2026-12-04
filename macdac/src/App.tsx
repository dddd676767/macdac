import { useMemo, useState } from 'react';
import './App.css';
import { CartSidebar } from './components/CartSidebar';
import { KitchenBoard } from './components/KitchenBoard';
import { CATEGORIES, MENU_ITEMS } from './data/menu';
import { useKitchenSocket } from './hooks/useKitchenSocket';
import type { CartItem, CategoryId, MenuItem } from './types';

function App() {
  const [category, setCategory] = useState<CategoryId>('all');
  const [cart, setCart] = useState<CartItem[]>([]);
  const { tcpConnected, kitchenState, statusMessage, clearStatusMessage, submitOrder } =
    useKitchenSocket();

  const items = useMemo(
    () =>
      category === 'all'
        ? MENU_ITEMS
        : MENU_ITEMS.filter((item) => item.category === category),
    [category]
  );

  const qtyMap = useMemo(
    () => new Map(cart.map((c) => [c.item.id, c.qty])),
    [cart]
  );

  const addItem = (item: MenuItem) => {
    setCart((prev) => {
      const existing = prev.find((c) => c.item.id === item.id);
      if (existing) {
        return prev.map((c) => (c.item.id === item.id ? { ...c, qty: c.qty + 1 } : c));
      }
      return [...prev, { item, qty: 1 }];
    });
  };

  const updateQty = (itemId: string, delta: number) => {
    setCart((prev) =>
      prev
        .map((c) => (c.item.id === itemId ? { ...c, qty: c.qty + delta } : c))
        .filter((c) => c.qty > 0)
    );
  };

  const handleCheckout = () => {
    if (cart.length === 0) return;
    if (submitOrder(cart)) {
      setCart([]);
    }
  };

  return (
    <div className="page">
      <header className="header">
        <div className="header-wrap">
          <div className="logo">
            <span className="logo-m">M</span>
            <div>
              <strong>МакДак</strong>
              <div className="small muted">Меню и заказ</div>
            </div>
          </div>

          <span className={`badge ${tcpConnected ? 'ok' : 'err'}`}>
            {tcpConnected ? 'Кухня онлайн' : 'Кухня офлайн'}
          </span>
        </div>
      </header>

      {statusMessage && (
        <div className="notice">
          <span>{statusMessage}</span>
          <button type="button" onClick={clearStatusMessage}>
            ✕
          </button>
        </div>
      )}

      <main className="layout">
        <div className="content">
          <div className="tabs">
            {CATEGORIES.map((cat) => (
              <button
                key={cat.id}
                type="button"
                className={`tab ${category === cat.id ? 'active' : ''}`}
                onClick={() => setCategory(cat.id)}
              >
                {cat.label}
              </button>
            ))}
          </div>

          <div className="menu-grid">
            {items.map((item) => {
              const qty = qtyMap.get(item.id) || 0;
              return (
                <article key={item.id} className="card">
                  <div className="card-emoji">{item.emoji}</div>
                  <div className="card-top">
                    <h3>{item.name}</h3>
                    <span className="price">{item.price} ₽</span>
                  </div>
                  <p className="muted small">{item.description}</p>
                  <div className="card-foot">
                    <span className="muted small">⏱ ~{item.prepSeconds} сек.</span>
                    {qty === 0 ? (
                      <button type="button" className="add-btn" onClick={() => addItem(item)}>
                        + В корзину
                      </button>
                    ) : (
                      <div className="qty-box">
                        <button type="button" onClick={() => updateQty(item.id, -1)}>
                          −
                        </button>
                        <span>{qty}</span>
                        <button type="button" onClick={() => updateQty(item.id, 1)}>
                          +
                        </button>
                      </div>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          <KitchenBoard kitchenState={kitchenState} />
        </div>

        <CartSidebar
          cart={cart}
          queueLength={kitchenState.queueLength}
          tcpConnected={tcpConnected}
          onUpdateQty={updateQty}
          onClearCart={() => setCart([])}
          onCheckout={handleCheckout}
        />
      </main>
    </div>
  );
}

export default App;
