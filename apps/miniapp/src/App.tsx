import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { patch, post, put, remove, request } from './api'
import { telegramApp } from './telegram'

type View = 'shop' | 'cart' | 'orders' | 'wallet' | 'rewards' | 'profile'
type Category = { id: string; parent_id?: string | null; name: string; slug: string; description?: string | null; image_url?: string | null; children?: Category[]; products?: Product[] }
type InputField = { key: string; label: string; required?: boolean; type?: string }
type Product = {
  id: string; category_id: string; name: string; description?: string | null
  price: number | string | null; pricing_mode: 'fixed' | 'mobile_card' | 'usdt'
  usdt_rate?: number | string | null; discount_percent: number | string
  currency: string; details?: Record<string, unknown> | null
  input_fields?: InputField[] | null; available_quantity: number | string | null
}
type CartItem = {
  id: string; product_id: string; product_name: string; pricing_mode: string
  unit_price: number | string; face_value?: number | null; usdt_amount?: number | string | null
  usdt_rate?: number | string | null; payable_etb?: number | string | null
  discount_percent?: number | string | null; currency: string; quantity: number
  customer_input: Record<string, string>; is_gift: boolean
  recipient_data?: Record<string, string> | null; input_fields: InputField[]
  available_quantity?: number | string | null
}
type Cart = { id: string; items: CartItem[]; subtotal_amount: number | string; currency: string | null }
type Account = { id: string; method: string; label: string; account_name: string; account_number: string; instructions?: string | null }
type Order = {
  id: string; order_number: string; status: string; subtotal_amount: number | string
  discount_amount: number | string; total_amount: number | string; currency: string
  expires_at: string; created_at: string; items: Array<{ id: string; product_name: string; unit_price: number | string; quantity: number; face_value?: number | null; usdt_amount?: number | string | null; customer_input?: Record<string, string> | null; fulfillment_status: string }>
  payment_accounts?: Account[]
}
type Profile = { full_name: string; telegram_username?: string | null; phone?: string | null; bep20_address?: string | null; polygon_address?: string | null; member_since: string; orders_total: number; orders_completed: number }
type Wallet = { balance: number | string; currency: string }
type Deposit = { id: string; amount: number | string; currency: string; method: string; status: string; claimed_reference?: string | null; review_reason?: string | null; created_at: string }
type Recipient = { id: string; label: string; recipient_data: Record<string, string> }
type Campaign = { id: string; name: string; description?: string | null; reward_type: string; reward_value: number | string; currency: string; remaining_claims?: number | null; ends_at?: string | null }
type LuckyDraw = { id: string; name: string; description?: string | null; prize_product_name: string; ends_at: string; remaining_entries?: number | null }
type ReferralCampaign = { campaign_id: string; name: string; description?: string | null; reward_type: string; reward_value: number | string; currency: string; referrals_required: number; minimum_qualifying_order_amount?: number | string | null; max_winners?: number | null; eligible_product_names: string[]; starts_at: string; ends_at?: string | null }
type RewardPreview = { is_valid: boolean; message?: string | null; subtotal_amount: number | string; eligible_subtotal_amount: number | string; discount_amount: number | string; total_amount: number | string; currency: string }

const money = (value: number | string | null | undefined, currency = 'ETB') =>
  `${Number(value ?? 0).toLocaleString('en-US', { maximumFractionDigits: 2 })} ${currency}`
const date = (value?: string | null) => value ? new Date(value).toLocaleString() : '—'
const statusLabel = (value: string) => value.replaceAll('_', ' ').toLowerCase().replace(/^\w/, c => c.toUpperCase())

function App() {
  const tg = telegramApp()
  const [token, setToken] = useState('')
  const [authState, setAuthState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [authError, setAuthError] = useState('')
  const [customerName, setCustomerName] = useState('Customer')
  const [customerPhone, setCustomerPhone] = useState('')
  const [telegramUsername, setTelegramUsername] = useState('')
  const [view, setView] = useState<View>('shop')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const [categories, setCategories] = useState<Category[]>([])
  const [category, setCategory] = useState<Category | null>(null)
  const [product, setProduct] = useState<Product | null>(null)
  const [cart, setCart] = useState<Cart | null>(null)
  const [orders, setOrders] = useState<Order[]>([])
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)
  const [accounts, setAccounts] = useState<Account[]>([])
  const [wallet, setWallet] = useState<Wallet | null>(null)
  const [deposits, setDeposits] = useState<Deposit[]>([])
  const [transactions, setTransactions] = useState<Array<Record<string, unknown>>>([])
  const [profile, setProfile] = useState<Profile | null>(null)
  const [recipients, setRecipients] = useState<Recipient[]>([])
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [luckyDraws, setLuckyDraws] = useState<LuckyDraw[]>([])
  const [referralCampaigns, setReferralCampaigns] = useState<ReferralCampaign[]>([])
  const [rewards, setRewards] = useState<Array<Record<string, unknown>>>([])
  const [milestones, setMilestones] = useState<Array<Record<string, unknown>>>([])
  const [referralProgress, setReferralProgress] = useState<Array<Record<string, unknown>>>([])

  const [quantity, setQuantity] = useState(1)
  const [faceValue, setFaceValue] = useState('50')
  const [amountInput, setAmountInput] = useState('1')
  const [amountMode, setAmountMode] = useState<'usdt' | 'budget'>('usdt')
  const [customerInput, setCustomerInput] = useState<Record<string, string>>({})
  const [isGift, setIsGift] = useState(false)
  const [giftName, setGiftName] = useState('')
  const [giftPhone, setGiftPhone] = useState('')
  const [giftTelegram, setGiftTelegram] = useState('')
  const [savedRecipientId, setSavedRecipientId] = useState('')
  const [rewardCode, setRewardCode] = useState('')
  const [rewardPreview, setRewardPreview] = useState<RewardPreview | null>(null)
  const [depositAmount, setDepositAmount] = useState('')
  const [depositMethod, setDepositMethod] = useState<'telebirr' | 'bank_transfer'>('telebirr')
  const [depositReference, setDepositReference] = useState('')
  const [depositAccountId, setDepositAccountId] = useState('')
  const [cbeReceiptUrl, setCbeReceiptUrl] = useState('')
  const [paymentMethod, setPaymentMethod] = useState<'telebirr' | 'bank_transfer'>('telebirr')
  const [paymentReference, setPaymentReference] = useState('')
  const [paymentAccountId, setPaymentAccountId] = useState('')
  const [profilePhone, setProfilePhone] = useState('')
  const [cryptoBep20, setCryptoBep20] = useState('')
  const [cryptoPolygon, setCryptoPolygon] = useState('')
  const [recipientLabel, setRecipientLabel] = useState('')
  const [recipientDetails, setRecipientDetails] = useState('')

  const auth = useCallback(async () => {
    tg?.ready()
    tg?.expand()
    const initData = tg?.initData ?? ''
    if (!initData) {
      setAuthState('error')
      setAuthError('Open Bro Code Store from its Telegram bot menu button to sign in securely.')
      return
    }
    try {
      const result = await request<{
        access_token: string
        customer: { full_name: string; phone?: string | null; telegram_username?: string | null }
      }>(
        '/miniapp/auth', undefined, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ init_data: initData }) },
      )
      const customerProfile = await request<Profile>('/miniapp/profile', result.access_token)
      setToken(result.access_token)
      setCustomerName(result.customer.full_name || 'Customer')
      setCustomerPhone(customerProfile.phone ?? result.customer.phone ?? '')
      setTelegramUsername(result.customer.telegram_username ?? '')
      setProfile(customerProfile)
      setProfilePhone(customerProfile.phone ?? '')
      setCryptoBep20(customerProfile.bep20_address ?? '')
      setCryptoPolygon(customerProfile.polygon_address ?? '')
      setAuthState('ready')
    } catch (err) {
      setAuthState('error')
      setAuthError(err instanceof Error ? err.message : 'Telegram sign-in failed')
    }
  }, [tg])

  useEffect(() => { void auth() }, [auth])

  const run = useCallback(async <T,>(action: () => Promise<T>, success?: string): Promise<T | undefined> => {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await action()
      if (success) setNotice(success)
      tg?.HapticFeedback?.notificationOccurred('success')
      return result
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Something went wrong'
      setError(message)
      tg?.HapticFeedback?.notificationOccurred('error')
      return undefined
    } finally {
      setBusy(false)
    }
  }, [tg])

  const loadCategories = useCallback(async () => {
    const data = await request<Category[]>('/catalog/categories')
    setCategories(data)
  }, [])

  const loadCart = useCallback(async () => {
    const data = await request<Cart>('/miniapp/cart', token)
    setCart(data)
  }, [token])

  const loadOrders = useCallback(async () => {
    const data = await request<Order[]>('/miniapp/orders', token)
    setOrders(data)
  }, [token])

  const loadWallet = useCallback(async () => {
    const [balance, depositRows, txRows] = await Promise.all([
      request<Wallet>('/miniapp/wallet', token),
      request<Deposit[]>('/miniapp/wallet/deposits', token),
      request<Array<Record<string, unknown>>>('/miniapp/wallet/transactions', token),
    ])
    setWallet(balance); setDeposits(depositRows); setTransactions(txRows)
  }, [token])

  const loadAccounts = useCallback(async () => {
    const data = await request<Account[]>('/miniapp/receiving-accounts', token)
    setAccounts(data)
  }, [token])

  const loadProfile = useCallback(async () => {
    const [data, saved] = await Promise.all([
      request<Profile>('/miniapp/profile', token),
      request<Recipient[]>('/miniapp/saved-recipients', token),
    ])
    setProfile(data); setRecipients(saved)
    setProfilePhone(data.phone ?? '')
    setCryptoBep20(data.bep20_address ?? '')
    setCryptoPolygon(data.polygon_address ?? '')
  }, [token])

  const loadRewards = useCallback(async () => {
    const [discounts, draws, referrals, mine, milestonesData, referralData] = await Promise.all([
      request<Campaign[]>('/miniapp/campaigns', token),
      request<LuckyDraw[]>('/miniapp/lucky-draws', token),
      request<ReferralCampaign[]>('/miniapp/referrals/campaigns', token),
      request<Array<Record<string, unknown>>>('/miniapp/my-rewards', token),
      request<Array<Record<string, unknown>>>('/miniapp/milestones/progress', token),
      request<Array<Record<string, unknown>>>('/miniapp/referrals/progress', token),
    ])
    setCampaigns(discounts); setLuckyDraws(draws); setReferralCampaigns(referrals)
    setRewards(mine); setMilestones(milestonesData); setReferralProgress(referralData)
  }, [token])

  useEffect(() => {
    if (authState !== 'ready' || !token) return
    void loadCategories()
    void loadCart()
  }, [authState, token, loadCategories, loadCart])

  useEffect(() => {
    if (authState !== 'ready') return
    if (view === 'cart') void loadCart()
    if (view === 'orders') void loadOrders()
    if (view === 'wallet') { void loadWallet(); void loadAccounts() }
    if (view === 'profile') void loadProfile()
    if (view === 'rewards') void loadRewards()
  }, [view, authState, loadCart, loadOrders, loadWallet, loadAccounts, loadProfile, loadRewards])

  const openCategory = async (item: Category) => {
    const detail = await run(() => request<Category>(`/catalog/category-by-id/${item.id}`))
    if (detail) setCategory(detail)
  }

  const openProduct = async (item: Product) => {
    const serverPrefill = await run(() =>
      request<Record<string, string>>(`/miniapp/products/${item.id}/prefill`, token),
    )
    const autofilled: Record<string, string> = serverPrefill ?? {}
    for (const field of item.input_fields ?? []) {
      const key = field.key.toLowerCase()
      const kind = (field.type ?? field.key).toLowerCase()
      if (!autofilled[field.key] && (kind === 'phone' || kind === 'phone_number' || key === 'phone_number') && customerPhone) {
        autofilled[field.key] = customerPhone
      } else if (!autofilled[field.key] && (kind === 'telegram_username' || key === 'telegram_username') && telegramUsername) {
        autofilled[field.key] = telegramUsername
      } else if (!autofilled[field.key] && (kind === 'bep20_address' || key === 'bep20_address') && profile?.bep20_address) {
        autofilled[field.key] = profile.bep20_address
      } else if (!autofilled[field.key] && (kind === 'polygon_address' || key === 'polygon_address') && profile?.polygon_address) {
        autofilled[field.key] = profile.polygon_address
      }
    }
    setProduct(item); setQuantity(1); setFaceValue('50'); setAmountInput('1')
    setAmountMode('usdt'); setCustomerInput(autofilled); setIsGift(false)
    setGiftName(''); setGiftPhone(''); setGiftTelegram(''); setSavedRecipientId('')
  }

  const usdtAmount = useMemo(() => {
    if (!product || product.pricing_mode !== 'usdt') return 0
    const entered = Number(amountInput)
    const rate = Number(product.usdt_rate ?? 0)
    if (!Number.isFinite(entered) || entered <= 0 || rate <= 0) return 0
    return amountMode === 'usdt' ? entered : Math.floor((Math.floor(entered) / rate) * 1_000_000) / 1_000_000
  }, [product, amountInput, amountMode])

  const usdtPrecisionValid = amountMode === 'budget' || /^\d+(?:\.\d{1,6})?$/.test(amountInput)

  const estimatedPrice = useMemo(() => {
    if (!product) return 0
    if (product.pricing_mode === 'usdt') return Math.ceil(usdtAmount * Number(product.usdt_rate ?? 0))
    if (product.pricing_mode === 'mobile_card') return Math.round(Number(faceValue || 0) * (1 - Number(product.discount_percent) / 100) * 100) / 100
    return Number(product.price ?? 0) * quantity
  }, [product, usdtAmount, faceValue, quantity])

  const addProduct = async () => {
    if (!product) return
    const missingField = (product.input_fields ?? []).find(
      field => field.required !== false && !String(customerInput[field.key] ?? "").trim(),
    )
    if (missingField) {
      setError(`Enter ${missingField.label}.`)
      return
    }
    const body: Record<string, unknown> = {
      product_id: product.id,
      quantity: product.pricing_mode === 'fixed' ? quantity : 1,
      customer_input: customerInput,
      is_gift: product.pricing_mode === 'fixed' && isGift,
    }
    if (product.pricing_mode === 'mobile_card') body.face_value = Number(faceValue)
    if (product.pricing_mode === 'usdt') body.usdt_amount = Number(usdtAmount.toFixed(6))
    if (isGift && product.pricing_mode === 'fixed') {
      if (savedRecipientId) body.saved_recipient_id = savedRecipientId
      else {
        const recipient: Record<string, string> = {}
        if (giftName.trim()) recipient.name = giftName.trim()
        if (giftPhone.trim()) recipient.phone = giftPhone.trim()
        if (giftTelegram.trim()) recipient.telegram = giftTelegram.trim()
        if (!Object.keys(recipient).length) { setError('Add gift recipient details or choose a saved recipient.'); return }
        body.recipient_data = recipient
      }
    }
    const result = await run(() => post<Cart>('/miniapp/cart/items', token, body), 'Added to cart')
    if (result) { setCart(result); setProduct(null); setView('cart') }
  }

  const updateQuantity = async (item: CartItem, next: number) => {
    const result = await run(() => patch<Cart>(`/miniapp/cart/items/${item.id}`, token, { quantity: next }))
    if (result) setCart(result)
  }

  const removeCartItem = async (item: CartItem) => {
    const result = await run(() => remove<Cart>(`/miniapp/cart/items/${item.id}`, token))
    if (result) setCart(result)
  }

  const previewReward = async () => {
    const result = await run(() => post<RewardPreview>('/miniapp/cart/reward-preview', token, { reward_code: rewardCode.trim() }))
    if (result) setRewardPreview(result)
  }

  const checkout = async () => {
    const result = await run(() => post<Order>('/miniapp/cart/checkout', token, { reward_code: rewardCode.trim() || null }), 'Order created')
    if (result) {
      setSelectedOrder(result)
      setCart({ id: '', items: [], subtotal_amount: 0, currency: null })
      await loadOrders()
      await loadAccounts()
      setView('orders')
    }
  }

  const openOrder = async (order: Order) => {
    const result = await run(() => request<Order>(`/miniapp/orders/${encodeURIComponent(order.order_number)}`, token))
    if (result) {
      setSelectedOrder(result)
      if (result.status === 'pending_payment') await loadAccounts()
    }
  }

  const payOrder = async (order: Order) => {
    if (!paymentReference.trim()) { setError('Enter your transaction reference or paste the CBE receipt link.'); return }
    const matchingAccounts = (order.payment_accounts ?? accounts).filter(a => a.method === paymentMethod)
    const receivingAccountId = paymentAccountId || (matchingAccounts.length === 1 ? matchingAccounts[0].id : '')
    if (matchingAccounts.length > 1 && !receivingAccountId) { setError('Choose the receiving account you paid.'); return }
    const result = await run(() => post<{ order_status: string }>(
      `/miniapp/orders/${encodeURIComponent(order.order_number)}/payment`, token,
      { method: paymentMethod, reference: paymentReference.trim(), pasted_text: paymentReference.trim(), receiving_account_id: receivingAccountId || undefined },
    ), 'Payment submitted for verification')
    if (result) { setPaymentReference(''); await loadOrders(); await openOrder(order) }
  }

  const payWithWallet = async (order: Order) => {
    const result = await run(() => post<{ order_status: string }>(
      `/miniapp/orders/${encodeURIComponent(order.order_number)}/wallet-payment`, token,
    ), 'Order paid from wallet')
    if (result) { await loadWallet(); await loadOrders(); await openOrder(order) }
  }

  const cancelOrder = async (order: Order) => {
    const result = await run(() => post<Order>(
      `/miniapp/orders/${encodeURIComponent(order.order_number)}/cancel`, token,
    ), 'Order cancelled')
    if (result) { setSelectedOrder(null); await loadOrders() }
  }

  const createDeposit = async () => {
    const body = {
      amount: Number(depositAmount),
      method: depositMethod,
      reference: depositMethod === 'telebirr' ? depositReference.trim() : undefined,
      receiving_account_id: depositAccountId || undefined,
      cbe_receipt_url: depositMethod === 'bank_transfer' ? cbeReceiptUrl.trim() : undefined,
    }
    const result = await run(() => post<Deposit>('/miniapp/wallet/deposits', token, body), 'Deposit request submitted')
    if (result) { setDepositAmount(''); setDepositReference(''); setCbeReceiptUrl(''); await loadWallet() }
  }

  const savePhone = async () => {
    const result = await run(() => put<{ phone: string }>('/miniapp/profile/phone', token, {
      phone: profilePhone.trim(),
    }), 'Phone number updated')
    if (result) {
      setCustomerPhone(result.phone)
      setProfile(current => current ? { ...current, phone: result.phone } : current)
    }
  }

  const saveCrypto = async () => {
    const result = await run(() => put('/miniapp/profile/crypto-addresses', token, {
      bep20_address: cryptoBep20.trim() || null,
      polygon_address: cryptoPolygon.trim() || null,
    }), 'Crypto addresses updated')
    if (result) await loadProfile()
  }

  const createRecipient = async () => {
    const fields = recipientDetails.split('\n').map((line: string) => line.split(':'))
    const data: Record<string, string> = {}
    for (const [key, ...rest] of fields) if (key?.trim() && rest.join(':').trim()) data[key.trim()] = rest.join(':').trim()
    const result = await run(() => post<Recipient>('/miniapp/saved-recipients', token, {
      label: recipientLabel.trim(), recipient_data: data,
    }), 'Recipient saved')
    if (result) { setRecipientLabel(''); setRecipientDetails(''); await loadProfile() }
  }

  const deleteRecipient = async (id: string) => {
    const result = await run(async () => {
      await remove<void>(`/miniapp/saved-recipients/${id}`, token)
      return true
    }, 'Recipient deleted')
    if (result) await loadProfile()
  }

  const claimCampaign = async (id: string) => {
    const result = await run(() => post('/miniapp/campaigns/' + id + '/claim', token), 'Campaign reward claimed')
    if (result) await loadRewards()
  }

  const enterDraw = async (id: string) => {
    const result = await run(() => post('/miniapp/lucky-draws/' + id + '/enter', token), 'Lucky draw entry submitted')
    if (result) await loadRewards()
  }

  const createInvite = async (campaign: ReferralCampaign) => {
    const result = await run(() => post<{ start_parameter: string }>('/miniapp/referrals/invites', token, { campaign_id: campaign.campaign_id }))
    if (result) {
        const botUsername = import.meta.env.VITE_TELEGRAM_BOT_USERNAME || 'urbrocodebot'
      const url = `https://t.me/${botUsername}?start=${encodeURIComponent(result.start_parameter)}`
      try { await navigator.clipboard.writeText(url); setNotice('Referral link copied') }
      catch { setNotice(url) }
    }
  }

  const changeView = (next: View) => {
    setView(next); setCategory(null); setProduct(null); setSelectedOrder(null)
    setError(''); setNotice('')
    tg?.HapticFeedback?.impactOccurred('light')
  }

  if (authState === 'loading') return <main className="auth-screen"><div className="brand-mark">BC</div><div className="spinner" /><p>Connecting to Bro Code Store…</p></main>
  if (authState === 'error') return <main className="auth-screen"><div className="brand-mark">BC</div><span className="eyebrow">BRO CODE STORE</span><h1>Secure sign-in required</h1><p>{authError}</p><button className="primary-button" onClick={() => { setAuthState('loading'); void auth() }}>Try again</button></main>

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-row"><div className="brand-mark small">BC</div><div><strong>Bro Code Store</strong><span>Digital essentials, delivered</span></div></div>
        <div className="top-actions"><span className="greeting">Hi, {customerName.split(' ')[0]}</span><button className="icon-button" onClick={() => { void loadCart() }} aria-label="Refresh cart">↻</button></div>
      </header>

      {(error || notice) && <div className={`toast ${error ? 'toast-error' : ''}`} onClick={() => { setError(''); setNotice('') }}>{error || notice}<button aria-label="Dismiss">×</button></div>}

      <main className="content">
        {view === 'shop' && <section>
          <div className="hero"><span className="eyebrow">WELCOME BACK</span><h1>What do you need today?</h1><p>Bundles, subscriptions and digital services in one place.</p><div className="hero-stats"><span><b>Fast</b> fulfilment</span><span><b>Secure</b> payments</span><span><b>24/7</b> ordering</span></div></div>
          <div className="section-heading"><div><span className="eyebrow">EXPLORE</span><h2>{category?.name ?? 'Shop by category'}</h2></div>{category && <button className="text-button" onClick={() => setCategory(null)}>All categories</button>}</div>
          {category?.description && <p className="muted category-description">{category.description}</p>}
          {category?.children && category.children.length > 0 && <div className="category-grid">{category.children.map(item => <button className="category-card" key={item.id} onClick={() => void openCategory(item)}><span className="category-icon">✦</span><strong>{item.name}</strong><span>Browse products ↗</span></button>)}</div>}
          {category?.products && category.products.length > 0 && <div className="product-list">{category.products.map(item => <ProductCard key={item.id} product={item} onClick={() => openProduct(item)} />)}</div>}
          {!category && <div className="category-grid">{categories.map(item => <button className="category-card" key={item.id} onClick={() => void openCategory(item)}><span className="category-icon">{item.name.toLowerCase().includes('usdt') ? '₮' : item.name.toLowerCase().includes('service') ? '◇' : '✦'}</span><strong>{item.name}</strong><span>Explore category ↗</span></button>)}</div>}
          {category && (!category.children?.length && !category.products?.length) && <Empty title="Nothing available here yet" body="Please check back soon." />}
        </section>}

        {view === 'cart' && <section>
          <div className="page-heading"><span className="eyebrow">YOUR SELECTION</span><h1>Shopping cart</h1><p>Review your items before checkout.</p></div>
          {!cart?.items.length ? <Empty title="Your cart is empty" body="Explore the catalogue and add something you need." action={<button className="primary-button" onClick={() => changeView('shop')}>Browse products</button>} /> : <>
            <div className="stack-list">{cart.items.map(item => <article className="surface cart-item" key={item.id}>
              <div className="item-top"><div><strong>{item.product_name}</strong><span className="muted small-text">{item.pricing_mode === 'usdt' ? `${item.usdt_amount} USDT` : item.pricing_mode === 'mobile_card' ? `${item.face_value} ETB face value` : `Qty ${item.quantity}`}</span></div><strong>{money(Number(item.unit_price) * item.quantity, item.currency)}</strong></div>
              {Object.entries(item.customer_input ?? {}).map(([key, value]) => <p className="muted small-text" key={key}>{key}: {value}</p>)}
              {item.is_gift && <p className="muted small-text">Gift order</p>}
              <div className="item-actions">{item.pricing_mode === 'fixed' && <div className="stepper"><button onClick={() => void updateQuantity(item, Math.max(1, item.quantity - 1))}>−</button><span>{item.quantity}</span><button onClick={() => void updateQuantity(item, Math.min(20, item.quantity + 1))}>+</button></div>}<button className="danger-link" onClick={() => void removeCartItem(item)}>Remove</button></div>
            </article>)}</div>
            <div className="surface checkout-card"><div className="total-row"><span>Subtotal</span><strong>{money(cart.subtotal_amount, cart.currency ?? 'ETB')}</strong></div>
              <label className="field-label">Reward code <span className="muted">Optional</span></label><div className="inline-field"><input value={rewardCode} onChange={e => { setRewardCode(e.target.value); setRewardPreview(null) }} placeholder="Enter reward code" /><button className="secondary-button" onClick={() => void previewReward()} disabled={busy || !rewardCode.trim()}>Apply</button></div>
              {rewardPreview && <div className={`preview-result ${rewardPreview.is_valid ? 'valid' : 'invalid'}`}><span>{rewardPreview.message}</span><strong>{rewardPreview.is_valid ? `− ${money(rewardPreview.discount_amount, rewardPreview.currency)}` : 'Not applied'}</strong></div>}
              <button className="primary-button full-button" disabled={busy} onClick={() => void checkout()}>Continue to checkout · {money(rewardPreview?.is_valid ? rewardPreview.total_amount : cart.subtotal_amount, cart.currency ?? 'ETB')}</button>
              <p className="muted tiny-text">Prices, rewards and available stock are rechecked securely at checkout.</p>
            </div>
          </>}
        </section>}

        {view === 'orders' && <section>
          <div className="page-heading"><span className="eyebrow">PURCHASE HISTORY</span><h1>My orders</h1><p>Track your payments and fulfilment.</p></div>
          {!orders.length ? <Empty title="No orders yet" body="Your orders will appear here after checkout." action={<button className="primary-button" onClick={() => changeView('shop')}>Start shopping</button>} /> :
            <div className="stack-list">{orders.map(order => <button className="surface order-card" key={order.id} onClick={() => void openOrder(order)}><div className="item-top"><div><strong>{order.order_number}</strong><span className="muted small-text">{date(order.created_at)}</span></div><StatusPill value={order.status} /></div><div className="total-row"><span>{order.items.length} item(s)</span><strong>{money(order.total_amount, order.currency)}</strong></div><span className="text-button">View order details →</span></button>)}</div>}
        </section>}

        {view === 'wallet' && <section>
          <div className="page-heading"><span className="eyebrow">YOUR BALANCE</span><h1>Wallet</h1><p>Manage your store credit and deposits.</p></div>
          <div className="wallet-card"><span>AVAILABLE BALANCE</span><strong>{money(wallet?.balance ?? 0, wallet?.currency ?? 'ETB')}</strong><small>Use your wallet to pay eligible ETB orders.</small></div>
          <div className="surface form-card"><h3>Add funds</h3><label className="field-label">Amount (ETB)</label><input type="number" min="1" step="0.01" value={depositAmount} onChange={e => setDepositAmount(e.target.value)} placeholder="e.g. 500" />
            <label className="field-label">Payment method</label><div className="choice-row"><button className={depositMethod === 'telebirr' ? 'choice active' : 'choice'} onClick={() => { setDepositMethod('telebirr'); setDepositAccountId('') }}>Telebirr</button><button className={depositMethod === 'bank_transfer' ? 'choice active' : 'choice'} onClick={() => { setDepositMethod('bank_transfer'); setDepositAccountId('') }}>CBE Bank</button></div>
            {depositMethod === 'telebirr' ? <><label className="field-label">Telebirr transaction reference</label><input value={depositReference} onChange={e => setDepositReference(e.target.value)} placeholder="Transaction ID" /></> : <><label className="field-label">CBE receipt link</label><input value={cbeReceiptUrl} onChange={e => setCbeReceiptUrl(e.target.value)} placeholder="https://mbreciept.cbe.com.et/..." /></>}
            {accounts.filter(a => a.method === (depositMethod === 'telebirr' ? 'telebirr' : 'bank_transfer')).length > 1 && <><label className="field-label">Receiving account</label><select value={depositAccountId} onChange={e => setDepositAccountId(e.target.value)}><option value="">Choose an account</option>{accounts.filter(a => a.method === (depositMethod === 'telebirr' ? 'telebirr' : 'bank_transfer')).map(a => <option key={a.id} value={a.id}>{a.label} · {a.account_number}</option>)}</select></>}
            {accounts.filter(a => a.method === (depositMethod === 'telebirr' ? 'telebirr' : 'bank_transfer') && (!depositAccountId || a.id === depositAccountId)).map(a => <div className="account-box" key={a.id}><strong>{a.label}</strong><span>{a.account_name}</span><b>{a.account_number}</b>{a.instructions && <small>{a.instructions}</small>}</div>)}
            <button className="primary-button full-button" disabled={busy || !depositAmount || Number(depositAmount) <= 0 || (depositMethod === 'telebirr' ? !depositReference.trim() : !cbeReceiptUrl.trim())} onClick={() => void createDeposit()}>Submit deposit request</button>
            <p className="muted tiny-text">Deposits are not credited until the existing verification process approves them. Never send a payment to an unlisted account.</p>
          </div>
          <div className="section-heading"><h2>Recent deposits</h2></div>
          {!deposits.length ? <Empty title="No deposits yet" /> : <div className="stack-list">{deposits.map(d => <article className="surface history-row" key={d.id}><div><strong>{money(d.amount, d.currency)}</strong><span className="muted small-text">{d.method} · {date(d.created_at)}</span>{d.review_reason && <small className="muted">{d.review_reason}</small>}</div><StatusPill value={d.status} /></article>)}</div>}
          <div className="section-heading"><h2>Wallet activity</h2></div>
          {!transactions.length ? <p className="muted">No wallet transactions yet.</p> : <div className="stack-list">{transactions.map((t, i) => <article className="surface history-row" key={String(t.id ?? i)}><div><strong>{money(String(t.amount ?? 0), String(t.currency ?? 'ETB'))}</strong><span className="muted small-text">{String(t.transaction_type ?? 'Transaction')} · {date(String(t.created_at ?? ''))}</span></div><span className="muted small-text">{String(t.balance_after ?? '')} ETB</span></article>)}</div>}
        </section>}

        {view === 'rewards' && <section>
          <div className="page-heading"><span className="eyebrow">MORE VALUE</span><h1>Rewards & campaigns</h1><p>Claim offers, follow milestones and invite friends.</p></div>
          <div className="section-heading"><h2>Discount campaigns</h2></div>
          {!campaigns.length ? <Empty title="No active discount campaigns" /> : <div className="stack-list">{campaigns.map(c => <article className="surface campaign-card" key={c.id}><div className="item-top"><strong>{c.name}</strong><span className="reward-value">{c.reward_value}{c.reward_type === 'percentage' ? '%' : ` ${c.currency}`}</span></div>{c.description && <p className="muted">{c.description}</p>}<p className="muted small-text">{c.remaining_claims == null ? 'Limited-time offer' : `${c.remaining_claims} claims remaining`}</p><button className="secondary-button" onClick={() => void claimCampaign(c.id)}>Claim reward</button></article>)}</div>}
          <div className="section-heading"><h2>Lucky draws</h2></div>
          {!luckyDraws.length ? <p className="muted">No active lucky draws right now.</p> : <div className="stack-list">{luckyDraws.map(d => <article className="surface campaign-card" key={d.id}><strong>{d.name}</strong><p className="muted">Prize: {d.prize_product_name}</p><p className="muted small-text">Ends {date(d.ends_at)}</p><button className="secondary-button" onClick={() => void enterDraw(d.id)}>Enter draw</button></article>)}</div>}
          <div className="section-heading"><h2>Refer a friend</h2></div>
          {!referralCampaigns.length ? <p className="muted">No active referral campaigns right now.</p> : <div className="stack-list">{referralCampaigns.map(c => <article className="surface campaign-card" key={c.campaign_id}><strong>{c.name}</strong><p className="muted">{c.description}</p><p className="muted small-text">{c.referrals_required} qualified referral(s) required · Reward {c.reward_value} {c.currency}</p><button className="secondary-button" onClick={() => void createInvite(c)}>Create referral link</button></article>)}</div>}
          <div className="section-heading"><h2>Your rewards</h2></div>
          {!rewards.length ? <p className="muted">Your earned rewards will appear here.</p> : <div className="stack-list">{rewards.map((r, i) => <article className="surface history-row" key={String(r.claim_id ?? i)}><div><strong>{String(r.campaign_name ?? 'Reward')}</strong><span className="muted small-text">{String(r.reward_type ?? '')} · {String(r.claim_status ?? '')}</span></div><StatusPill value={String(r.delivery_status ?? r.claim_status ?? 'pending')} /></article>)}</div>}
          {milestones.length > 0 && <><div className="section-heading"><h2>Milestone progress</h2></div><div className="stack-list">{milestones.map((m, i) => <article className="surface history-row" key={String(m.id ?? i)}><div><strong>{String(m.name ?? 'Milestone')}</strong><span className="muted small-text">{String(m.completed_orders ?? 0)} / {String(m.minimum_completed_orders ?? 0)} completed orders</span></div><StatusPill value={String(m.claim_status ?? 'in progress')} /></article>)}</div></>}
          {referralProgress.length > 0 && <><div className="section-heading"><h2>Referral progress</h2></div><div className="stack-list">{referralProgress.map((r, i) => <article className="surface history-row" key={String(r.campaign_id ?? i)}><div><strong>{String(r.name ?? 'Referral campaign')}</strong><span className="muted small-text">{String(r.qualified_referrals ?? 0)} qualified · {String(r.pending_referrals ?? 0)} pending</span></div><StatusPill value={String(r.claim_status ?? 'in progress')} /></article>)}</div></>}
        </section>}

        {view === 'profile' && <section>
          <div className="page-heading"><span className="eyebrow">ACCOUNT</span><h1>Your profile</h1><p>Manage your account details and saved recipients.</p></div>
          <div className="surface profile-card"><div className="avatar">{customerName.slice(0, 1).toUpperCase()}</div><div><strong>{profile?.full_name ?? customerName}</strong><span className="muted">{profile?.telegram_username ? `@${profile.telegram_username}` : 'Telegram customer'}</span></div><div className="profile-stats"><div><strong>{profile?.orders_total ?? 0}</strong><span>Orders</span></div><div><strong>{profile?.orders_completed ?? 0}</strong><span>Completed</span></div><div><strong>{date(profile?.member_since).split(',')[0]}</strong><span>Member since</span></div></div></div>
          <div className="surface form-card"><h3>Phone number</h3><p className="muted small-text">Used to prefill matching checkout fields when applicable.</p><input type="tel" value={profilePhone} onChange={e => setProfilePhone(e.target.value)} placeholder="09… or +251…" /><button className="secondary-button full-button" disabled={busy || !profilePhone.trim()} onClick={() => void savePhone()}>Update phone number</button></div>
          <div className="surface form-card"><h3>Crypto addresses</h3><p className="muted small-text">These are saved profile details only. Bro Code Store does not process crypto payments or exchanges.</p><label className="field-label">BEP20 address</label><input value={cryptoBep20} onChange={e => setCryptoBep20(e.target.value)} placeholder="0x…" /><label className="field-label">Polygon address</label><input value={cryptoPolygon} onChange={e => setCryptoPolygon(e.target.value)} placeholder="0x…" /><button className="primary-button full-button" disabled={busy} onClick={() => void saveCrypto()}>Save addresses</button></div>
          <div className="surface form-card"><h3>Saved recipients</h3>{recipients.map(r => <div className="recipient-row" key={r.id}><div><strong>{r.label}</strong><span className="muted small-text">{Object.entries(r.recipient_data).map(([k,v]) => `${k}: ${v}`).join(' · ')}</span></div><button className="danger-link" onClick={() => void deleteRecipient(r.id)}>Delete</button></div>)}<label className="field-label">Recipient label</label><input value={recipientLabel} onChange={e => setRecipientLabel(e.target.value)} placeholder="e.g. My brother" /><label className="field-label">Recipient details</label><textarea value={recipientDetails} onChange={e => setRecipientDetails(e.target.value)} placeholder={'name: Alex\nphone: 09...\ntelegram: @alex'} rows={3} /><button className="secondary-button full-button" disabled={busy || !recipientLabel.trim() || !recipientDetails.trim()} onClick={() => void createRecipient()}>Save recipient</button></div>
        </section>}
      </main>

      <nav className="bottom-nav">
        {([
          ['shop', '⌂', 'Shop'], ['cart', '▣', 'Cart'], ['orders', '▤', 'Orders'],
          ['wallet', '◈', 'Wallet'], ['rewards', '✧', 'Rewards'], ['profile', '●', 'Profile'],
        ] as const).map(([key, icon, label]) => <button key={key} className={view === key ? 'nav-item selected' : 'nav-item'} onClick={() => changeView(key)}><span>{icon}</span><small>{label}</small>{key === 'cart' && (cart?.items.length ?? 0) > 0 && <i>{cart?.items.length}</i>}</button>)}
      </nav>

      {product && <div className="modal-backdrop" onClick={() => setProduct(null)}><section className="modal-sheet" onClick={e => e.stopPropagation()}>
        <div className="sheet-handle" /><div className="modal-heading"><div><span className="eyebrow">{product.pricing_mode === 'usdt' ? 'USDT PRODUCT' : product.pricing_mode === 'mobile_card' ? 'MOBILE CARD' : 'PRODUCT DETAILS'}</span><h2>{product.name}</h2></div><button className="icon-button" onClick={() => setProduct(null)}>×</button></div>
        {product.description && <p className="muted">{product.description}</p>}
        {product.pricing_mode === 'mobile_card' && <><label className="field-label">Face value (ETB) · minimum 50</label><input type="number" min="50" step="1" value={faceValue} onChange={e => setFaceValue(e.target.value)} /><p className="muted small-text">Discount: {product.discount_percent}%</p></>}
        {product.pricing_mode === 'usdt' && <><label className="field-label">Amount</label><div className="choice-row"><button className={amountMode === 'usdt' ? 'choice active' : 'choice'} onClick={() => setAmountMode('usdt')}>USDT amount</button><button className={amountMode === 'budget' ? 'choice active' : 'choice'} onClick={() => { setAmountMode('budget'); setAmountInput(String(Math.ceil(Number(product.usdt_rate ?? 200))) ) }}>ETB budget</button></div><input type="number" min={amountMode === 'usdt' ? '1' : String(product.usdt_rate ?? 200)} step={amountMode === 'usdt' ? '0.000001' : '1'} value={amountInput} onChange={e => setAmountInput(e.target.value)} /><p className="muted small-text">{!usdtPrecisionValid ? 'Use up to 6 decimal places.' : usdtAmount >= 1 ? `${usdtAmount.toFixed(6).replace(/0+$/, '').replace(/\.$/, '')} USDT · ${money(estimatedPrice)}` : 'Minimum purchase is 1 USDT.'} · Rate {product.usdt_rate} ETB/USDT</p></>}
        {product.pricing_mode === 'fixed' && <><div className="price-line"><span>Unit price</span><strong>{money(product.price, product.currency)}</strong></div><label className="field-label">Quantity</label><div className="stepper"><button onClick={() => setQuantity(Math.max(1, quantity - 1))}>−</button><span>{quantity}</span><button onClick={() => setQuantity(Math.min(20, quantity + 1))}>+</button></div></>}
        {(product.input_fields ?? []).map(field => <div key={field.key}><label className="field-label">{field.label}{field.required === false ? ' (optional)' : ''}</label><input type={field.type === 'number' ? 'number' : field.type === 'email' ? 'email' : field.type?.includes('phone') ? 'tel' : 'text'} value={customerInput[field.key] ?? ''} onChange={e => setCustomerInput(v => ({ ...v, [field.key]: e.target.value }))} placeholder={field.label} /></div>)}
        {product.pricing_mode === 'fixed' && <div className="gift-toggle"><label><input type="checkbox" checked={isGift} onChange={e => setIsGift(e.target.checked)} /> This is a gift</label></div>}
        {isGift && product.pricing_mode === 'fixed' && <div className="gift-fields"><label className="field-label">Use saved recipient</label><select value={savedRecipientId} onChange={e => setSavedRecipientId(e.target.value)}><option value="">Enter new recipient details</option>{recipients.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}</select>{!savedRecipientId && <><label className="field-label">Recipient name</label><input value={giftName} onChange={e => setGiftName(e.target.value)} placeholder="Name" /><label className="field-label">Phone</label><input value={giftPhone} onChange={e => setGiftPhone(e.target.value)} placeholder="Phone number" /><label className="field-label">Telegram username</label><input value={giftTelegram} onChange={e => setGiftTelegram(e.target.value)} placeholder="@username" /></>}</div>}
        <div className="modal-total"><span>Estimated total</span><strong>{money(estimatedPrice, product.pricing_mode === 'usdt' ? 'ETB' : product.currency)}</strong></div>
        <button className="primary-button full-button" disabled={busy || (product.pricing_mode === 'usdt' && (usdtAmount < 1 || !usdtPrecisionValid)) || (product.pricing_mode === 'mobile_card' && Number(faceValue) < 50)} onClick={() => void addProduct()}>Add to cart</button>
      </section></div>}

      {selectedOrder && <div className="modal-backdrop" onClick={() => setSelectedOrder(null)}><section className="modal-sheet order-sheet" onClick={e => e.stopPropagation()}>
        <div className="sheet-handle" /><div className="modal-heading"><div><span className="eyebrow">ORDER DETAILS</span><h2>{selectedOrder.order_number}</h2></div><button className="icon-button" onClick={() => setSelectedOrder(null)}>×</button></div>
        <StatusPill value={selectedOrder.status} /><div className="stack-list compact-list">{selectedOrder.items.map(item => <div className="order-line" key={item.id}><span>{item.product_name} × {item.quantity}</span><strong>{money(Number(item.unit_price) * item.quantity, selectedOrder.currency)}</strong></div>)}</div>
        <div className="total-row"><span>Total</span><strong>{money(selectedOrder.total_amount, selectedOrder.currency)}</strong></div>
        {selectedOrder.status === 'pending_payment' && <><div className="account-list">{(selectedOrder.payment_accounts ?? accounts).filter(a => a.method === paymentMethod).map(a => <div className="account-box" key={a.id}><strong>{a.label}</strong><span>{a.account_name}</span><b>{a.account_number}</b>{a.instructions && <small>{a.instructions}</small>}</div>)}</div>{(selectedOrder.payment_accounts ?? accounts).filter(a => a.method === paymentMethod).length > 1 && <><label className="field-label">Receiving account you paid</label><select value={paymentAccountId} onChange={e => setPaymentAccountId(e.target.value)}><option value="">Choose an account</option>{(selectedOrder.payment_accounts ?? accounts).filter(a => a.method === paymentMethod).map(a => <option key={a.id} value={a.id}>{a.label} ? {a.account_number}</option>)}</select></>}<label className="field-label">Payment method</label><div className="choice-row"><button className={paymentMethod === 'telebirr' ? 'choice active' : 'choice'} onClick={() => { setPaymentMethod('telebirr'); setPaymentAccountId('') }}>Telebirr</button><button className={paymentMethod === 'bank_transfer' ? 'choice active' : 'choice'} onClick={() => { setPaymentMethod('bank_transfer'); setPaymentAccountId('') }}>CBE Bank</button></div><label className="field-label">Transaction reference or CBE receipt link</label><textarea rows={2} value={paymentReference} onChange={e => setPaymentReference(e.target.value)} placeholder="Paste transaction ID or CBE receipt link" /><button className="primary-button full-button" disabled={busy || !paymentReference.trim()} onClick={() => void payOrder(selectedOrder)}>Submit payment</button>{selectedOrder.currency === 'ETB' && <button className="secondary-button full-button" disabled={busy} onClick={() => void payWithWallet(selectedOrder)}>Pay with wallet</button>}<button className="danger-link full-button" onClick={() => void cancelOrder(selectedOrder)}>Cancel order</button><p className="muted tiny-text">Order expires {date(selectedOrder.expires_at)}. Payments are verified by the store; this app cannot approve payments.</p></>}
        {selectedOrder.status.toLowerCase() !== 'pending_payment' && <p className="muted small-text">Current status: {statusLabel(selectedOrder.status)}. Fulfilment details are shown when authorized by the store.</p>}
      </section></div>}
      {busy && <div className="busy-indicator"><span className="spinner tiny" /> Working…</div>}
    </div>
  )
}

function ProductCard({ product, onClick }: { product: Product; onClick: () => void }) {
  const price = product.pricing_mode === 'usdt'
    ? `From 1 USDT · ${product.usdt_rate} ETB/USDT`
    : product.pricing_mode === 'mobile_card'
      ? `${product.discount_percent}% discount`
      : money(product.price, product.currency)
  return <button className="surface product-card" onClick={onClick}><div className="product-symbol">{product.pricing_mode === 'usdt' ? '₮' : product.pricing_mode === 'mobile_card' ? '▣' : '✦'}</div><div className="product-copy"><strong>{product.name}</strong><span className="muted small-text">{product.description || 'Tap to view options'}</span><b>{price}</b></div><span className="product-arrow">→</span></button>
}

function StatusPill({ value }: { value: string }) {
  const normalized = value.toLowerCase()
  const tone = ['completed', 'paid', 'verified', 'delivered', 'fulfilled', 'approved'].some(x => normalized.includes(x))
    ? 'good' : ['rejected', 'failed', 'cancelled', 'expired'].some(x => normalized.includes(x)) ? 'bad' : 'pending'
  return <span className={`status-pill ${tone}`}>{statusLabel(value)}</span>
}

function Empty({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return <div className="empty-state"><span>◇</span><strong>{title}</strong>{body && <p>{body}</p>}{action}</div>
}

export default App
