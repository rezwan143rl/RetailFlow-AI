from decimal import Decimal
from django.shortcuts import render, redirect
from django.contrib.auth.hashers import make_password, check_password
from .models import Product, Customer, Sale, Alert
import requests


def get_logged_in_customer(request):
    customer_id = request.session.get('customer_id')
    if not customer_id:
        return None
    return Customer.objects.filter(id=customer_id).first()


def get_cart(request):
    return request.session.setdefault('cart', {})


def save_cart(request, cart):
    request.session['cart'] = cart
    request.session.modified = True


def get_cart_items(request):
    cart = get_cart(request)
    items = []
    total = Decimal('0.00')
    for product_id, quantity in cart.items():
        try:
            product = Product.objects.get(id=int(product_id))
        except Product.DoesNotExist:
            continue
        item_total = product.price * quantity
        items.append({
            'product': product,
            'quantity': quantity,
            'total': item_total,
        })
        total += item_total
    return items, total


def home(request):
    customer = get_logged_in_customer(request)
    if not customer:
        return redirect('login')

    products = Product.objects.all()
    counts = {
        'products': products.count(),
        'customers': Customer.objects.count(),
        'sales': Sale.objects.count(),
        'alerts': Alert.objects.count(),
    }
    return render(request, 'home.html', {
        'products': products,
        'counts': counts,
        'customer': customer,
    })


def customers(request):
    customer = get_logged_in_customer(request)
    customers_list = Customer.objects.all()
    return render(request, 'customers.html', {
        'customers': customers_list,
        'customer': customer,
    })


def sales(request):
    customer = get_logged_in_customer(request)
    sales_list = Sale.objects.select_related('product', 'customer').all()
    return render(request, 'sales.html', {
        'sales': sales_list,
        'customer': customer,
    })


def alerts(request):
    customer = get_logged_in_customer(request)
    alerts_list = Alert.objects.select_related('product').all()
    return render(request, 'alerts.html', {
        'alerts': alerts_list,
        'customer': customer,
    })


def cart(request):
    customer = get_logged_in_customer(request)
    if not customer:
        return redirect('login')

    items, total = get_cart_items(request)
    cart_message = request.session.pop('cart_message', None)
    return render(request, 'cart.html', {
        'customer': customer,
        'items': items,
        'total': total,
        'cart_message': cart_message,
    })


def add_to_cart(request, product_id):
    customer = get_logged_in_customer(request)
    if not customer:
        return redirect('login')
    if request.method != 'POST':
        return redirect('home')

    try:
        quantity = int(request.POST.get('quantity', '1'))
    except ValueError:
        quantity = 1
    quantity = max(1, quantity)

    cart = get_cart(request)
    product_key = str(product_id)
    cart[product_key] = cart.get(product_key, 0) + quantity
    save_cart(request, cart)
    request.session['cart_message'] = f'Added {quantity} item(s) to your cart.'
    return redirect('cart')


def remove_from_cart(request, product_id):
    customer = get_logged_in_customer(request)
    if not customer:
        return redirect('login')
    cart = get_cart(request)
    cart.pop(str(product_id), None)
    save_cart(request, cart)
    return redirect('cart')


def update_cart(request):
    customer = get_logged_in_customer(request)
    if not customer:
        return redirect('login')
    if request.method == 'POST':
        cart = get_cart(request)
        for key in list(cart.keys()):
            qty_str = request.POST.get(f'quantity_{key}')
            if qty_str is None:
                continue
            try:
                qty = int(qty_str)
            except ValueError:
                qty = 0
            if qty > 0:
                cart[key] = qty
            else:
                cart.pop(key, None)
        save_cart(request, cart)
    return redirect('cart')


def checkout(request):
    customer = get_logged_in_customer(request)
    if not customer:
        return redirect('login')
    if request.method != 'POST':
        return redirect('cart')

    items, total = get_cart_items(request)
    if not items:
        request.session['cart_message'] = 'Your cart is empty.'
        return redirect('cart')

    for item in items:
        product = item['product']
        quantity = item['quantity']
        Sale.objects.create(product=product, customer=customer, quantity=quantity)
        product.stock = max(0, product.stock - quantity)
        product.save()
        requests.post('http://localhost:5678/webhook-test/buy-product', json={
            'id': product.id,
            'quantity': quantity,
            'customer_id': customer.id,
        })

    save_cart(request, {})
    request.session['cart_message'] = 'Purchase completed successfully.'
    return redirect('cart')


def signup(request):
    customer = get_logged_in_customer(request)
    if customer:
        return redirect('home')

    errors = []

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip().lower()
        phone = request.POST.get('phone', '').strip()
        birthdate = request.POST.get('birthdate', '').strip()
        address = request.POST.get('address', '').strip()
        password = request.POST.get('password', '')
        password_confirm = request.POST.get('password_confirm', '')

        if not name or not email or not password or not password_confirm or not birthdate or not address:
            errors.append('All fields are required.')
        if password != password_confirm:
            errors.append('Passwords do not match.')
        if Customer.objects.filter(email=email).exists():
            errors.append('A customer with that email already exists.')

        if not errors:
            try:
                new_customer = Customer.objects.create(
                    name=name,
                    email=email,
                    phone=phone,
                    birthdate=birthdate,
                    address=address,
                    password=make_password(password),
                )
            except ValueError:
                errors.append('Please enter a valid birthdate.')
            else:
                request.session['customer_id'] = new_customer.id
                return redirect('home')

    return render(request, 'signup.html', {
        'customer': customer,
        'errors': errors,
    })


def login(request):
    customer = get_logged_in_customer(request)
    if customer:
        return redirect('home')

    errors = []

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        password = request.POST.get('password', '')

        if not email or not password:
            errors.append('Email and password are required.')
        else:
            account = Customer.objects.filter(email=email).first()
            if not account or not check_password(password, account.password):
                errors.append('Invalid email or password.')
            else:
                request.session['customer_id'] = account.id
                return redirect('home')

    return render(request, 'login.html', {
        'customer': customer,
        'errors': errors,
    })


def logout(request):
    request.session.pop('customer_id', None)
    return redirect('login')


def buy_product(request, product_id):
    customer = get_logged_in_customer(request)
    if not customer:
        return redirect('login')

    try:
        quantity = int(request.POST.get('quantity', request.GET.get('quantity', '1')))
    except ValueError:
        quantity = 1
    quantity = max(1, quantity)

    product = Product.objects.get(id=product_id)
    quantity = min(quantity, product.stock)

    Sale.objects.create(product=product, customer=customer, quantity=quantity)
    product.stock = max(0, product.stock - quantity)
    product.save()

    requests.post('http://localhost:5678/webhook-test/buy-product', json={
        'id': product.id,
        'quantity': quantity,
        'customer_id': customer.id,
    })

    return redirect('home')
