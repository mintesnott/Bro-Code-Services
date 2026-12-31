import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

interface Category {
  id: string
  parent_id: string | null
  name: string
  slug: string
  description: string | null
  image_url: string | null
  sort_order: number
  is_active: boolean
}

interface InputField {
  key: string
  label: string
  required: boolean
  type: string
}

interface Product {
  id: string
  category_id: string
  name: string
  description: string | null
  price: string | null
  cost_price: string | null
  pricing_mode: 'fixed' | 'mobile_card' | 'usdt'
  usdt_rate: string | null
  discount_percent: string
  currency: string
  stock_quantity: number | string
  reserved_quantity: number | string
  available_quantity: number | string
  details: Record<string, unknown> | null
  input_fields: InputField[] | null
  sort_order: number
  is_active: boolean
}

type Tab = 'products' | 'categories'

type PendingDelete =
  | { kind: 'category'; item: Category }
  | { kind: 'product'; item: Product }

const inputTypes = ['text', 'number', 'email', 'phone', 'ethio_telecom_phone_number', 'safaricom_phone_number', 'bep20_address', 'polygon_address']

const inputClass =
  'mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100'

const labelClass = 'block text-xs font-semibold text-slate-600'

function ActiveBadge({ active }: { active: boolean }) {
  return (
    <span className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
      active
        ? 'bg-green-50 text-green-700'
        : 'bg-slate-100 text-slate-500'
    }`}>
      {active ? 'Active' : 'Inactive'}
    </span>
  )
}

function Modal({
  title,
  children,
  onClose,
}: {
  title: string
  children: React.ReactNode
  onClose: () => void
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-slate-950/50 p-4">
      <div className="my-auto max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white shadow-xl">
        <div className="sticky top-0 flex items-center justify-between border-b border-slate-200 bg-white px-5 py-4">
          <h2 className="text-lg font-bold text-brand-dark">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-red-600 px-3 py-1 text-lg text-white hover:bg-red-700"
          >
            {'\u00D7'}
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

export default function CatalogPage() {
  const { token } = useAuth()

  const [tab, setTab] = useState<Tab>('products')
  const [categories, setCategories] = useState<Category[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [categoryModalError, setCategoryModalError] = useState('')
  const [productModalError, setProductModalError] = useState('')
  const [search, setSearch] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [reloadKey, setReloadKey] = useState(0)
  const [pendingDelete, setPendingDelete] = useState<PendingDelete | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')

  const [categoryModal, setCategoryModal] = useState(false)
  const [editingCategory, setEditingCategory] = useState<Category | null>(null)

  const [productModal, setProductModal] = useState(false)
  const [editingProduct, setEditingProduct] = useState<Product | null>(null)

  const [categoryForm, setCategoryForm] = useState({
    name: '',
    slug: '',
    parent_id: '',
    description: '',
    image_url: '',
    sort_order: '0',
    is_active: true,
  })

  const [productForm, setProductForm] = useState({
    category_id: '',
    name: '',
    description: '',
    price: '',
    cost_price: '',
    pricing_mode: 'fixed' as 'fixed' | 'mobile_card' | 'usdt',
    usdt_rate: '',
    discount_percent: '20',
    currency: 'ETB',
    stock_quantity: '0',
    details: '{}',
    sort_order: '0',
    is_active: true,
  })

  const [inputFields, setInputFields] = useState<InputField[]>([])

  useEffect(() => {
    let active = true

    async function loadCatalog() {
      if (!token) return

      setLoading(true)
      setError('')

      try {
        const [categoryResult, productResult] = await Promise.all([
          apiRequest<Category[]>('/admin/categories', {}, token),
          apiRequest<Product[]>('/admin/products', {}, token),
        ])

        if (active) {
          setCategories(categoryResult)
          setProducts(productResult)
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load catalog.')
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadCatalog()

    return () => {
      active = false
    }
  }, [token, reloadKey])

  const filteredProducts = useMemo(() => {
    const query = search.trim().toLowerCase()

    return products.filter((product) => {
      const matchesSearch =
        !query ||
        product.name.toLowerCase().includes(query) ||
        (product.description ?? '').toLowerCase().includes(query)

      let matchesCategory = categoryFilter === 'all'
      let currentCategoryId: string | null = product.category_id
      const visitedCategoryIds = new Set<string>()

      while (!matchesCategory && currentCategoryId && !visitedCategoryIds.has(currentCategoryId)) {
        if (currentCategoryId === categoryFilter) {
          matchesCategory = true
          break
        }

        visitedCategoryIds.add(currentCategoryId)
        currentCategoryId =
          categories.find((category) => category.id === currentCategoryId)?.parent_id ?? null
      }

      return matchesSearch && matchesCategory
    })
  }, [products, categories, search, categoryFilter])

  const categoryTree = useMemo(() => {
    const childrenByParent = new Map<string, Category[]>()

    categories.forEach((category) => {
      const parentKey = category.parent_id ?? '__root__'
      const siblings = childrenByParent.get(parentKey) ?? []
      siblings.push(category)
      childrenByParent.set(parentKey, siblings)
    })

    childrenByParent.forEach((siblings) => {
      siblings.sort(
        (a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name),
      )
    })

    const flattened: Array<{ category: Category; depth: number }> = []
    const visited = new Set<string>()

    function visit(parentId: string | null, depth: number) {
      const parentKey = parentId ?? '__root__'

      for (const category of childrenByParent.get(parentKey) ?? []) {
        if (visited.has(category.id)) continue

        visited.add(category.id)
        flattened.push({ category, depth })
        visit(category.id, depth + 1)
      }
    }

    visit(null, 0)

    // Keep orphaned or malformed categories visible instead of hiding them.
    categories
      .filter((category) => !visited.has(category.id))
      .sort((a, b) => a.name.localeCompare(b.name))
      .forEach((category) => {
        if (visited.has(category.id)) return
        visited.add(category.id)
        flattened.push({ category, depth: 0 })
        visit(category.id, 1)
      })

    return flattened
  }, [categories])

  const invalidParentIds = useMemo(() => {
    const invalidIds = new Set<string>()
    if (!editingCategory) return invalidIds

    invalidIds.add(editingCategory.id)

    let changed = true
    while (changed) {
      changed = false

      categories.forEach((category) => {
        if (
          category.parent_id &&
          invalidIds.has(category.parent_id) &&
          !invalidIds.has(category.id)
        ) {
          invalidIds.add(category.id)
          changed = true
        }
      })
    }

    return invalidIds
  }, [categories, editingCategory])

  const filteredCategories = useMemo(() => {
    const query = search.trim().toLowerCase()
    if (!query) return categoryTree

    const visibleIds = new Set<string>()

    categoryTree.forEach(({ category }) => {
      if (
        !category.name.toLowerCase().includes(query) &&
        !category.slug.toLowerCase().includes(query)
      ) {
        return
      }

      let current: Category | undefined = category
      while (current && !visibleIds.has(current.id)) {
        visibleIds.add(current.id)
        current = categories.find((item) => item.id === current?.parent_id)
      }
    })

    return categoryTree.filter(({ category }) => visibleIds.has(category.id))
  }, [categoryTree, categories, search])

  function categoryPath(id: string) {
    const names: string[] = []
    const visited = new Set<string>()
    let current = categories.find((category) => category.id === id)

    while (current && !visited.has(current.id)) {
      visited.add(current.id)
      names.unshift(current.name)
      current = current.parent_id
        ? categories.find((category) => category.id === current?.parent_id)
        : undefined
    }

    return names.length ? names.join(' / ') : 'Unknown category'
  }

  function openNewCategory() {
    setCategoryModalError('')
    setEditingCategory(null)
    setCategoryForm({
      name: '',
      slug: '',
      parent_id: '',
      description: '',
      image_url: '',
      sort_order: '0',
      is_active: true,
    })
    setCategoryModal(true)
  }

  function openEditCategory(category: Category) {
    setCategoryModalError('')
    setEditingCategory(category)
    setCategoryForm({
      name: category.name,
      slug: category.slug,
      parent_id: category.parent_id ?? '',
      description: category.description ?? '',
      image_url: category.image_url ?? '',
      sort_order: String(category.sort_order),
      is_active: category.is_active,
    })
    setCategoryModal(true)
  }

  function openNewProduct() {
    setProductModalError('')
    setEditingProduct(null)
    setProductForm({
      category_id: categories[0]?.id ?? '',
      name: '',
      description: '',
      price: '',
      cost_price: '',
      pricing_mode: 'fixed',
      usdt_rate: '',
      discount_percent: '20',
      currency: 'ETB',
      stock_quantity: '0',
      details: '{}',
      sort_order: '0',
      is_active: true,
    })
    setInputFields([])
    setProductModal(true)
  }

  function openEditProduct(product: Product) {
    setProductModalError('')
    setEditingProduct(product)
    setProductForm({
      category_id: product.category_id,
      name: product.name,
      description: product.description ?? '',
      price: product.price ?? '',
      cost_price: product.cost_price ?? '',
      pricing_mode: product.pricing_mode ?? 'fixed',
      usdt_rate: product.usdt_rate ?? '',
      discount_percent: String(product.discount_percent ?? '20'),
      currency: product.currency,
      stock_quantity: String(product.stock_quantity),
      details: JSON.stringify(product.details ?? {}, null, 2),
      sort_order: String(product.sort_order),
      is_active: product.is_active,
    })
    setInputFields(product.input_fields ?? [])
    setProductModal(true)
  }

  async function saveCategory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return

    setSaving(true)
    setCategoryModalError('')

    const payload = {
      name: categoryForm.name.trim(),
      slug: categoryForm.slug.trim() || null,
      parent_id: categoryForm.parent_id || null,
      description: categoryForm.description.trim() || null,
      image_url: categoryForm.image_url.trim() || null,
      sort_order: Number(categoryForm.sort_order),
      is_active: categoryForm.is_active,
    }

    try {
      if (editingCategory) {
        await apiRequest<Category>(
          `/admin/categories/${editingCategory.id}`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          token,
        )
      } else {
        await apiRequest<Category>(
          '/admin/categories',
          { method: 'POST', body: JSON.stringify(payload) },
          token,
        )
      }

      setCategoryModal(false)
      setCategoryModalError('')
      setReloadKey((value) => value + 1)
    } catch (err) {
      setCategoryModalError(err instanceof Error ? err.message : 'Unable to save category.')
    } finally {
      setSaving(false)
    }
  }

  async function saveProduct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return

    let details: Record<string, unknown>

    try {
      const parsed: unknown = JSON.parse(productForm.details || '{}')

      if (
        parsed === null ||
        typeof parsed !== 'object' ||
        Array.isArray(parsed)
      ) {
        throw new Error('Product details must be a JSON object.')
      }

      details = parsed as Record<string, unknown>
    } catch (err) {
      setProductModalError(err instanceof Error ? err.message : 'Invalid product details JSON.')
      return
    }

    if (!productForm.category_id) {
      setProductModalError('Please create a category before adding a product.')
      return
    }

    if (productForm.pricing_mode === 'fixed') {
      if (!productForm.price || Number(productForm.price) <= 0) {
        setProductModalError('Enter a valid selling price for this fixed-price product.')
        return
      }
      if (!productForm.cost_price.trim() || Number(productForm.cost_price) < 0) {
        setProductModalError('Enter the acquisition cost for this fixed-price product.')
        return
      }
    } else if (productForm.pricing_mode === 'mobile_card') {
      const discount = Number(productForm.discount_percent)
      if (!Number.isFinite(discount) || discount < 0 || discount >= 100) {
        setProductModalError('Mobile Card discount must be at least 0% and less than 100%.')
        return
      }
    } else {
      const selectedCategory = categories.find((category) => category.id === productForm.category_id)
      const rate = Number(productForm.usdt_rate)
      if (selectedCategory?.slug !== 'usdt') {
        setProductModalError('USDT pricing is only available in the category whose slug is usdt. Update the existing USDT category slug first.')
        return
      }
      if (!productForm.usdt_rate.trim() || !Number.isFinite(rate) || rate <= 0) {
        setProductModalError('Enter a valid ETB-per-USDT rate.')
        return
      }
    }

    const stock = Number(productForm.stock_quantity)
    if (!Number.isFinite(stock) || stock < 0) {
      setProductModalError('Enter a valid non-negative inventory balance.')
      return
    }
    if (productForm.pricing_mode === 'usdt' && Number(stock.toFixed(6)) !== stock) {
      setProductModalError('USDT inventory supports up to 6 decimal places.')
      return
    }

    setSaving(true)
    setProductModalError('')

    const payload = {
      category_id: productForm.category_id,
      name: productForm.name.trim(),
      description: productForm.description.trim() || null,
      price: productForm.pricing_mode === 'usdt'
        ? null
        : productForm.pricing_mode === 'mobile_card'
          ? '1.00'
          : productForm.price,
      cost_price: productForm.pricing_mode === 'fixed' ? productForm.cost_price.trim() : null,
      pricing_mode: productForm.pricing_mode,
      usdt_rate: productForm.pricing_mode === 'usdt' ? productForm.usdt_rate : null,
      discount_percent: productForm.pricing_mode === 'usdt' ? '0' : productForm.discount_percent,
      currency: productForm.pricing_mode === 'fixed' ? productForm.currency.toUpperCase() : 'ETB',
      stock_quantity: Number(productForm.stock_quantity),
      details,
      input_fields: inputFields,
      sort_order: Number(productForm.sort_order),
      is_active: productForm.is_active,
    }

    try {
      if (editingProduct) {
        await apiRequest<Product>(
          `/admin/products/${editingProduct.id}`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          token,
        )
      } else {
        await apiRequest<Product>(
          '/admin/products',
          { method: 'POST', body: JSON.stringify(payload) },
          token,
        )
      }

      setProductModal(false)
      setProductModalError('')
      setReloadKey((value) => value + 1)
    } catch (err) {
      setProductModalError(err instanceof Error ? err.message : 'Unable to save product.')
    } finally {
      setSaving(false)
    }
  }

  async function toggleCategory(category: Category) {
    if (!token) return
    setError('')

    try {
      await apiRequest<Category>(
        `/admin/categories/${category.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ is_active: !category.is_active }),
        },
        token,
      )
      setReloadKey((value) => value + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update category.')
    }
  }

  async function toggleProduct(product: Product) {
    if (!token) return
    setError('')

    try {
      await apiRequest<Product>(
        `/admin/products/${product.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ is_active: !product.is_active }),
        },
        token,
      )
      setReloadKey((value) => value + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update product.')
    }
  }

  function deleteCategory(category: Category) {
    setDeleteError('')
    setPendingDelete({ kind: 'category', item: category })
  }

  function deleteProduct(product: Product) {
    setDeleteError('')
    setPendingDelete({ kind: 'product', item: product })
  }

  async function confirmDelete() {
    if (!token || !pendingDelete || deleting) return

    const { kind, item } = pendingDelete
    const endpoint = kind === 'category'
      ? `/admin/categories/${item.id}`
      : `/admin/products/${item.id}`

    setDeleting(true)
    setDeleteError('')

    try {
      await apiRequest<void>(endpoint, { method: 'DELETE' }, token)
      setPendingDelete(null)
      setReloadKey((value) => value + 1)
    } catch (err) {
      setDeleteError(
        err instanceof Error ? err.message : `Unable to delete ${kind}.`,
      )
    } finally {
      setDeleting(false)
    }
  }

  function updateInputField(
    index: number,
    field: keyof InputField,
    value: string | boolean,
  ) {
    setInputFields((current) =>
      current.map((item, itemIndex) =>
        itemIndex === index ? { ...item, [field]: value } : item,
      ),
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-extrabold text-brand-dark">Catalog</h2>
          <p className="mt-1 text-sm text-slate-500">
            Manage product categories, products, and customer input fields.
          </p>
        </div>

        <button
          type="button"
          onClick={tab === 'products' ? openNewProduct : openNewCategory}
          disabled={tab === 'products' ? categories.length === 0 : false}
          className="rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
        >
          + Add {tab === 'products' ? 'Product' : 'Category'}
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Total products</p>
          <p className="mt-1 text-2xl font-bold text-brand-dark">{products.length}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Active products</p>
          <p className="mt-1 text-2xl font-bold text-green-700">
            {products.filter((item) => item.is_active).length}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Categories</p>
          <p className="mt-1 text-2xl font-bold text-brand-dark">{categories.length}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Active categories</p>
          <p className="mt-1 text-2xl font-bold text-green-700">
            {categories.filter((item) => item.is_active).length}
          </p>
        </div>
      </div>

      <div className="flex gap-2 border-b border-slate-200">
        {(['products', 'categories'] as const).map((item) => (
          <button
            key={item}
            type="button"
            onClick={() => {
              setTab(item)
              setSearch('')
              setError('')
            }}
            className={`border-b-2 px-4 py-3 text-sm font-semibold capitalize ${
              tab === item
                ? 'border-brand text-brand'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            {item}
          </button>
        ))}
      </div>

      {error && (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          <span>{error}</span>
          <button type="button" onClick={() => setError('')} className="font-bold">
            {'\u00D7'}
          </button>
        </div>
      )}

      <div className="flex flex-col gap-3 sm:flex-row">
        <input
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder={tab === 'products' ? 'Search products...' : 'Search categories...'}
          className={`${inputClass} mt-0 flex-1`}
        />

        {tab === 'products' && (
          <select
            value={categoryFilter}
            onChange={(event) => setCategoryFilter(event.target.value)}
            className={`${inputClass} mt-0 sm:max-w-xs`}
          >
            <option value="all">All categories</option>
            {categoryTree.map(({ category }) => (
              <option key={category.id} value={category.id}>
                {categoryPath(category.id)}
              </option>
            ))}
          </select>
        )}
      </div>

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
          Loading catalog...
        </div>
      ) : tab === 'products' ? (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          {filteredProducts.length === 0 ? (
            <div className="p-10 text-center text-sm text-slate-500">
              No products found.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-5 py-3">Product</th>
                    <th className="px-5 py-3">Category</th>
                    <th className="px-5 py-3">Price</th>
                    <th className="px-5 py-3">Inventory</th>
                    <th className="px-5 py-3">Customer fields</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredProducts.map((product) => (
                    <tr key={product.id} className="hover:bg-slate-50">
                      <td className="px-5 py-4">
                        <p className="font-semibold text-brand-dark">{product.name}</p>
                        <p className="mt-1 max-w-xs truncate text-xs text-slate-500">
                          {product.description || 'No description'}
                        </p>
                      </td>
                      <td className="px-5 py-4 text-slate-600">
                        {categoryPath(product.category_id)}
                      </td>
                      <td className="px-5 py-4 font-semibold text-slate-700">
                        {product.pricing_mode === 'mobile_card' ? (
                          <span>Face-value pricing <span className="block text-xs font-normal text-slate-500">{product.discount_percent}% customer discount</span></span>
                        ) : product.pricing_mode === 'usdt' ? (
                          <span>{Number(product.usdt_rate).toLocaleString('en', { maximumFractionDigits: 6 })} ETB <span className="block text-xs font-normal text-slate-500">per USDT</span></span>
                        ) : (
                          `${Number(product.price).toLocaleString('en')} ${product.currency}`
                        )}
                      </td>
                      <td className="px-5 py-4 text-xs text-slate-600">
                        <p>
                          {product.pricing_mode === 'mobile_card' ? 'Face value' : product.pricing_mode === 'usdt' ? 'USDT balance' : 'Physical'}:{' '}
                          <strong>{Number(product.stock_quantity).toLocaleString('en', { maximumFractionDigits: 6 })}{product.pricing_mode === 'mobile_card' ? ' ETB' : product.pricing_mode === 'usdt' ? ' USDT' : ''}</strong>
                        </p>
                        <p>
                          Reserved: <strong>{Number(product.reserved_quantity).toLocaleString('en', { maximumFractionDigits: 6 })}{product.pricing_mode === 'mobile_card' ? ' ETB' : product.pricing_mode === 'usdt' ? ' USDT' : ''}</strong>
                        </p>
                        <p className={Number(product.available_quantity) > 0 ? 'text-green-700' : 'text-red-600'}>
                          Available: <strong>{Number(product.available_quantity).toLocaleString('en', { maximumFractionDigits: 6 })}{product.pricing_mode === 'mobile_card' ? ' ETB' : product.pricing_mode === 'usdt' ? ' USDT' : ''}</strong>
                        </p>
                      </td>
                      <td className="px-5 py-4 text-slate-600">
                        {product.input_fields?.length ?? 0}
                      </td>
                      <td className="px-5 py-4">
                        <ActiveBadge active={product.is_active} />
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => openEditProduct(product)}
                            className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100"
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => void toggleProduct(product)}
                            className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100"
                          >
                            {product.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                          <button
                            type="button"
                            onClick={() => void deleteProduct(product)}
                            className="rounded-md border border-red-200 px-2.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50"
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          {filteredCategories.length === 0 ? (
            <div className="p-10 text-center text-sm text-slate-500">
              No categories found.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[700px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-5 py-3">Category</th>
                    <th className="px-5 py-3">Slug</th>
                    <th className="px-5 py-3">Parent</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredCategories.map(({ category, depth }) => (
                    <tr key={category.id} className="hover:bg-slate-50">
                      <td className="px-5 py-4 font-semibold text-brand-dark">
                        <div
                          className="flex items-center gap-2"
                          style={{ paddingLeft: `${depth * 24}px` }}
                        >
                          {depth > 0 && (
                            <span className="text-slate-400" aria-hidden="true">
                              &gt;
                            </span>
                          )}
                          <span>{category.name}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4 text-slate-500">{category.slug}</td>
                      <td className="px-5 py-4 text-slate-500">
                        {category.parent_id ? categoryPath(category.parent_id) : 'Root'}
                      </td>
                      <td className="px-5 py-4">
                        <ActiveBadge active={category.is_active} />
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => openEditCategory(category)}
                            className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100"
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => void toggleCategory(category)}
                            className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100"
                          >
                            {category.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                          <button
                            type="button"
                            onClick={() => void deleteCategory(category)}
                            className="rounded-md border border-red-200 px-2.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50"
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {categoryModal && (
        <Modal
          title={editingCategory ? 'Edit category' : 'Create category'}
          onClose={() => { setCategoryModal(false); setCategoryModalError('') }}
        >
          <form onSubmit={(event) => void saveCategory(event)} className="space-y-4">
            {categoryModalError && <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{categoryModalError}</div>}
            <div>
              <label className={labelClass}>Category name *</label>
              <input
                required
                maxLength={120}
                value={categoryForm.name}
                onChange={(event) => setCategoryForm({ ...categoryForm, name: event.target.value })}
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Slug (optional)</label>
              <input
                maxLength={160}
                value={categoryForm.slug}
                onChange={(event) => setCategoryForm({ ...categoryForm, slug: event.target.value })}
                placeholder="Leave blank to generate automatically"
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Parent category</label>
              <select
                value={categoryForm.parent_id}
                onChange={(event) => setCategoryForm({ ...categoryForm, parent_id: event.target.value })}
                className={inputClass}
              >
                <option value="">No parent (root category)</option>
                {categoryTree
                  .filter(({ category }) => !invalidParentIds.has(category.id))
                  .map(({ category }) => (
                    <option key={category.id} value={category.id}>
                      {categoryPath(category.id)}
                    </option>
                  ))}
              </select>
            </div>

            <div>
              <label className={labelClass}>Description</label>
              <textarea
                rows={3}
                value={categoryForm.description}
                onChange={(event) => setCategoryForm({ ...categoryForm, description: event.target.value })}
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Image URL (optional)</label>
              <input
                type="url"
                value={categoryForm.image_url}
                onChange={(event) => setCategoryForm({ ...categoryForm, image_url: event.target.value })}
                className={inputClass}
              />
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className={labelClass}>Sort order</label>
                <input
                  type="number"
                  value={categoryForm.sort_order}
                  onChange={(event) => setCategoryForm({ ...categoryForm, sort_order: event.target.value })}
                  className={inputClass}
                />
              </div>
              <label className="flex items-center gap-2 pt-6 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={categoryForm.is_active}
                  onChange={(event) => setCategoryForm({ ...categoryForm, is_active: event.target.checked })}
                />
                Active
              </label>
            </div>

            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button type="button" onClick={() => { setCategoryModal(false); setCategoryModalError('') }} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">
                Cancel
              </button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                {saving ? 'Saving...' : 'Save category'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {productModal && (
        <Modal
          title={editingProduct ? 'Edit product' : 'Create product'}
          onClose={() => { setProductModal(false); setProductModalError('') }}
        >
          <form onSubmit={(event) => void saveProduct(event)} className="space-y-4">
            {productModalError && <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{productModalError}</div>}
            <div>
              <label className={labelClass}>Product name *</label>
              <input
                required
                maxLength={150}
                value={productForm.name}
                onChange={(event) => setProductForm({ ...productForm, name: event.target.value })}
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Category *</label>
              <select
                required
                value={productForm.category_id}
                onChange={(event) => setProductForm({ ...productForm, category_id: event.target.value })}
                className={inputClass}
              >
                <option value="">Select category</option>
                {categoryTree.map(({ category }) => (
                  <option key={category.id} value={category.id}>
                    {categoryPath(category.id)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className={labelClass}>Description</label>
              <textarea
                rows={3}
                value={productForm.description}
                onChange={(event) => setProductForm({ ...productForm, description: event.target.value })}
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Pricing mode *</label>
              <select
                required
                value={productForm.pricing_mode}
                onChange={(event) => {
                  const nextMode = event.target.value as 'fixed' | 'mobile_card' | 'usdt'
                  setProductForm({
                    ...productForm,
                    pricing_mode: nextMode,
                    price: nextMode === 'fixed' && productForm.pricing_mode !== 'fixed' ? '' : productForm.price,
                    usdt_rate: productForm.usdt_rate,
                    currency: nextMode === 'fixed' ? productForm.currency : 'ETB',
                    discount_percent: nextMode === 'usdt' ? '0' : productForm.discount_percent,
                  })
                }}
                className={inputClass}
              >
                <option value="fixed">Fixed price</option>
                <option value="mobile_card">Mobile Card (customer enters face value)</option>
                <option
                  value="usdt"
                  disabled={categories.find((category) => category.id === productForm.category_id)?.slug !== 'usdt'}
                >
                  USDT (customer enters USDT amount or ETB budget)
                </option>
              </select>
              {categories.find((category) => category.id === productForm.category_id)?.slug !== 'usdt' && (
                <p className="mt-1 text-xs text-slate-500">
                  To enable USDT pricing, first set the existing USDT category slug to <strong>usdt</strong>.
                </p>
              )}
            </div>

            {productForm.pricing_mode === 'fixed' ? (
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className={labelClass}>Price *</label>
                <input
                  required
                  type="number"
                  min="0.01"
                  step="0.01"
                  value={productForm.price}
                  onChange={(event) => setProductForm({ ...productForm, price: event.target.value })}
                  className={inputClass}
                />
              </div>
              <div>
                <label className={labelClass}>Currency *</label>
                <input
                  required
                  minLength={3}
                  maxLength={3}
                  value={productForm.currency}
                  onChange={(event) => setProductForm({ ...productForm, currency: event.target.value })}
                  className={inputClass}
                />
              </div>
            </div>
            ) : productForm.pricing_mode === 'mobile_card' ? (
              <div className="space-y-3 rounded-lg border border-slate-200 p-3">
                <div>
                  <label className={labelClass}>Customer discount (%) *</label>
                  <input
                    required
                    type="number"
                    min="0"
                    max="99.99"
                    step="0.01"
                    value={productForm.discount_percent}
                    onChange={(event) => setProductForm({ ...productForm, discount_percent: event.target.value })}
                    className={inputClass}
                  />
                </div>
                <p className="text-xs text-slate-500">
                  Customers pay the entered face value minus this discount. Buying cost is calculated automatically at 20% below the selling price. Currency is ETB.
                </p>
              </div>
            ) : (
              <div className="space-y-2 rounded-lg border border-slate-200 p-3">
                <div>
                  <label className={labelClass}>Exchange rate (ETB per 1 USDT) *</label>
                  <input
                    required
                    type="number"
                    min="0.000001"
                    step="0.000001"
                    value={productForm.usdt_rate}
                    onChange={(event) => setProductForm({ ...productForm, usdt_rate: event.target.value })}
                    className={inputClass}
                  />
                </div>
                <p className="text-xs text-slate-500">
                  Customers can enter a USDT amount or an ETB budget. The payable ETB total is rounded up to a whole birr. USDT products do not support discounts or acquisition-cost entries.
                </p>
              </div>
            )}

            {productForm.pricing_mode === 'fixed' && (
            <div>
              <label className={labelClass}>Acquisition cost (ETB) *</label>
              <input
                required={!editingProduct}
                type="number"
                min="0"
                step="0.01"
                value={productForm.cost_price}
                onChange={(event) => setProductForm({ ...productForm, cost_price: event.target.value })}
                className={inputClass}
              />
              <p className="mt-1 text-xs text-slate-500">
                Your cost to acquire or provide this product, not its selling price.
              </p>
            </div>
            )}

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className={labelClass}>
                  {productForm.pricing_mode === 'mobile_card'
                    ? 'Face-value stock (ETB) *'
                    : productForm.pricing_mode === 'usdt'
                      ? 'Total USDT balance *'
                      : 'Physical stock quantity *'}
                </label>
                <input
                  required
                  type="number"
                  min="0"
                  step={productForm.pricing_mode === 'usdt' ? '0.000001' : '1'}
                  value={productForm.stock_quantity}
                  onChange={(event) => setProductForm({ ...productForm, stock_quantity: event.target.value })}
                  className={inputClass}
                />
                {editingProduct && (
                  <p className="mt-1 text-xs text-slate-500">
                    Reserved: {Number(editingProduct.reserved_quantity).toLocaleString('en', { maximumFractionDigits: 6 })}{editingProduct.pricing_mode === 'usdt' ? ' USDT' : editingProduct.pricing_mode === 'mobile_card' ? ' ETB' : ''}. Stock cannot be reduced below this amount.
                  </p>
                )}
              </div>
              <div>
                <label className={labelClass}>Sort order</label>
                <input
                  type="number"
                  value={productForm.sort_order}
                onChange={(event) => setProductForm({ ...productForm, sort_order: event.target.value })}
                  className={inputClass}
                />
              </div>
            </div>

            <section className="space-y-3 rounded-xl border border-slate-200 p-4">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-brand-dark">Customer input fields</h3>
                  <p className="mt-1 text-xs text-slate-500">
                    Information customers must provide when ordering.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setInputFields((current) => [
                    ...current,
                    { key: '', label: '', type: 'text', required: true },
                  ])}
                  className="rounded-lg border border-blue-200 px-3 py-2 text-xs font-semibold text-brand hover:bg-blue-50"
                >
                  + Add field
                </button>
              </div>

              {inputFields.length === 0 && (
                <p className="rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
                  No customer input fields configured.
                </p>
              )}

              {inputFields.map((field, index) => (
                <div key={index} className="space-y-3 rounded-lg bg-slate-50 p-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label className={labelClass}>Field key *</label>
                      <input
                        required
                        value={field.key}
                        onChange={(event) => updateInputField(index, 'key', event.target.value)}
                        placeholder="e.g. phone_number"
                        className={inputClass}
                      />
                    </div>
                    <div>
                      <label className={labelClass}>Customer label *</label>
                      <input
                        required
                        value={field.label}
                        onChange={(event) => updateInputField(index, 'label', event.target.value)}
                        placeholder="e.g. Phone number"
                        className={inputClass}
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <select
                      value={field.type}
                      onChange={(event) => updateInputField(index, 'type', event.target.value)}
                      className={`${inputClass} mt-0 max-w-40`}
                    >
                      {inputTypes.map((type) => (
                        <option key={type} value={type}>{type}</option>
                      ))}
                    </select>

                    <label className="flex items-center gap-2 text-xs text-slate-600">
                      <input
                        type="checkbox"
                        checked={field.required}
                        onChange={(event) => updateInputField(index, 'required', event.target.checked)}
                      />
                      Required
                    </label>

                    <button
                      type="button"
                      onClick={() => setInputFields((current) => current.filter((_, i) => i !== index))}
                      className="text-xs font-semibold text-red-600 hover:underline"
                    >
                      Remove field
                    </button>
                  </div>
                </div>
              ))}
            </section>

            <div>
              <label className={labelClass}>Additional details (JSON object)</label>
              <textarea
                rows={5}
                spellCheck={false}
                value={productForm.details}
                onChange={(event) => setProductForm({ ...productForm, details: event.target.value })}
                className={`${inputClass} font-mono text-xs`}
              />
              <p className="mt-1 text-[11px] text-slate-400">
                Example: {'{"duration": "30 days", "network": "5G"}'}
              </p>
            </div>

            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={productForm.is_active}
                onChange={(event) => setProductForm({ ...productForm, is_active: event.target.checked })}
              />
              Active
            </label>

            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button type="button" onClick={() => { setProductModal(false); setProductModalError('') }} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">
                Cancel
              </button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                {saving ? 'Saving...' : 'Save product'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {pendingDelete && (
        <Modal
          title={`Delete ${pendingDelete.kind}`}
          onClose={() => {
            if (!deleting) {
              setPendingDelete(null)
              setDeleteError('')
            }
          }}
        >
          <div className="space-y-4">
            <p className="text-sm text-slate-700">
              Are you sure you want to delete "{pendingDelete.item.name}"?
              This action cannot be undone.
            </p>
            {deleteError && (
              <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                {deleteError}
              </div>
            )}
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button
                type="button"
                disabled={deleting}
                onClick={() => {
                  setPendingDelete(null)
                  setDeleteError('')
                }}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => void confirmDelete()}
                className="rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {deleting ? 'Deleting...' : 'Confirm delete'}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
