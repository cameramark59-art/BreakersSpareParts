from pathlib import Path

admin = r'''{% extends "base.html" %}
{% block content %}
<style>
.admin-classic{max-width:1250px;margin:35px auto;padding:0 20px;color:#26332d}
.admin-top{display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap;border-bottom:1px solid #dce3de;padding-bottom:25px;margin-bottom:28px}
.admin-brand{font-size:13px;letter-spacing:3px;color:#718078;font-weight:bold}
.admin-top h1{font-family:Georgia,serif;font-size:34px;margin:8px 0;color:#183c2b}
.admin-top p{color:#77837b;margin:0}
.admin-link{background:#183c2b;color:white;padding:13px 20px;border-radius:5px;text-decoration:none;font-size:13px;font-weight:bold}
.admin-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin-bottom:30px}
.admin-stat,.admin-panel{background:#fff;border:1px solid #e0e6e1;border-radius:7px;box-shadow:0 4px 15px #172b1d08}
.admin-stat{padding:24px}
.admin-stat span{font-size:11px;letter-spacing:1.5px;color:#7b887f;font-weight:bold}
.admin-stat h2{font-family:Georgia,serif;font-size:34px;color:#183c2b;margin:12px 0 0}
.admin-panel{padding:28px;margin-bottom:30px}
.admin-panel h2{font-family:Georgia,serif;color:#183c2b;font-size:25px;margin:0 0 8px}
.admin-muted{color:#829087;font-size:14px;margin-bottom:24px}
.admin-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:19px}
.admin-classic label{display:block;font-size:13px;font-weight:bold;color:#405247;margin-bottom:8px}
.admin-classic input,.admin-classic select,.admin-classic textarea{width:100%;padding:13px;border:1px solid #d7e0d9;border-radius:5px;background:#fbfcfb;color:#26332d;font:14px Arial;box-sizing:border-box}
.admin-wide{grid-column:1/-1}
.admin-publish{margin-top:20px;padding:15px 25px;background:#183c2b;color:white;border:0;border-radius:5px;font-weight:bold;cursor:pointer}
.admin-product{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:19px 0;border-top:1px solid #e8ede9}
.admin-product h3{margin:0 0 7px;color:#263b30}
.admin-product p{margin:0 0 8px;color:#839087;font-size:13px}
.admin-price{font-weight:bold;color:#1d633c;font-size:17px}
.admin-actions{display:flex;align-items:center;gap:12px}
.admin-actions a{color:#315b40;text-decoration:none;font-weight:bold;font-size:13px}
.admin-delete{background:#f8eeee;color:#a43b3b;border:0;padding:10px 13px;border-radius:4px;cursor:pointer}
@media(max-width:650px){.admin-stats,.admin-grid{grid-template-columns:1fr}.admin-wide{grid-column:auto}.admin-panel{padding:19px}.admin-product{align-items:flex-start;flex-direction:column}.admin-top h1{font-size:27px}}
</style>
<section class="admin-classic">
<header class="admin-top">
<div><div class="admin-brand">BREAKERS SPARE PARTS · ADMINISTRATION</div><h1>Management Dashboard</h1><p>Your automotive marketplace control centre.</p></div>
<a href="/messages" class="admin-link">CUSTOMER MESSAGES →</a>
</header>
<div class="admin-stats">
<div class="admin-stat"><span>TOTAL PRODUCTS</span><h2>{{ products|length }}</h2></div>
<div class="admin-stat"><span>REGISTERED CUSTOMERS</span><h2>{{ customers }}</h2></div>
<div class="admin-stat"><span>TOTAL MESSAGES</span><h2>{{ unread_messages }}</h2></div>
</div>
<div class="admin-panel">
<h2>＋ Add New Spare Part</h2><p class="admin-muted">Enter product information and upload photographs.</p>
<form action="/admin/product/add" method="POST" enctype="multipart/form-data">
<div class="admin-grid">
<div><label>Product Name *</label><input name="name" placeholder="e.g. Toyota Engine" required></div>
<div><label>Car Brand</label><input name="brand" placeholder="e.g. Toyota"></div>
<div><label>Compatible Car Model</label><input name="car_model" placeholder="e.g. Corolla 2010-2015"></div>
<div><label>Category</label><input name="category" placeholder="e.g. Engine, Brakes, Battery"></div>
<div><label>Price in British Pounds (£) *</label><input type="number" name="price" min="0.01" step="0.01" placeholder="125.00" required></div>
<div><label>Product Condition *</label><select name="condition" required><option value="New">Brand New</option><option value="Second Hand">Second-Hand</option></select></div>
<div><label>Available Quantity *</label><input type="number" name="stock" min="0" value="1" required></div>
<div><label>Product Pictures (Maximum 5)</label><input type="file" name="images" accept=".jpg,.jpeg,.png,.webp" multiple onchange="if(this.files.length>5){alert('Maximum 5 pictures allowed');this.value='';}"></div>
<div class="admin-wide"><label>Product Description *</label><textarea name="description" rows="5" placeholder="Describe the product, condition and specifications..." required></textarea></div>
</div>
<button class="admin-publish" type="submit">PUBLISH PRODUCT →</button>
</form>
</div>
<div class="admin-panel">
<h2>Product Inventory</h2><p class="admin-muted">View and manage published products.</p>
{% for product in products %}
<div class="admin-product">
<div><h3>{{ product.name }}</h3><p>{{ product.brand }} · {{ product.car_model }} · {{ product.condition }}</p><div class="admin-price">£{{ "{:,.2f}".format(product.price) }}</div></div>
<div class="admin-actions"><a href="{{ url_for('product_detail', product_id=product.id) }}">VIEW PRODUCT</a>
<form action="{{ url_for('delete_product', product_id=product.id) }}" method="POST" onsubmit="return confirm('Delete this product?')"><button class="admin-delete" type="submit">DELETE</button></form></div>
</div>
{% else %}<p class="admin-muted">No products have been published yet.</p>{% endfor %}
</div>
</section>
{% endblock %}
'''

Path("templates/admin.html").write_text(admin)

for filename in [
    "templates/index.html",
    "templates/product_detail.html",
    "templates/products.html"
]:
    p = Path(filename)
    if not p.exists():
        continue
    s = p.read_text()
    s = s.replace('{{ "{:,.2f}".format(product.price) }} XAF',
                  '£{{ "{:,.2f}".format(product.price) }}')
    s = s.replace('{{ "{:,.2f}".format(product.price) }}',
                  '£{{ "{:,.2f}".format(product.price) }}')
    s = s.replace('££', '£')
    p.write_text(s)

print("Classic admin dashboard installed.")
print("Customer and admin product prices now display in GBP.")
