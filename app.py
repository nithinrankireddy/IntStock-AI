
from flask import Flask, render_template, request, redirect, url_for, flash
from config import Config
from models import db, Product
from groq import Groq
import markdown
import bleach
import json
import re

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)

with app.app_context():
    db.create_all()


# Dashboard
@app.route('/')
def home():
    total_products = Product.query.count()

    total_stock = db.session.query(
        db.func.sum(Product.quantity)
    ).scalar() or 0

    low_stock_products = Product.query.filter(
        Product.quantity < 5
    ).all()

    low_stock = len(low_stock_products)

    total_value = db.session.query(
        db.func.sum(Product.price * Product.quantity)
    ).scalar() or 0

    return render_template(
        'dashboard.html',
        total_products=total_products,
        total_stock=total_stock,
        low_stock=low_stock,
        total_value=total_value,
        low_stock_products=low_stock_products
    )

# View all products

# View all products
@app.route('/products')
def products():

    search = request.args.get('search', '').strip()
    category = request.args.get('category', '').strip()

    query = Product.query

    if search:
        query = query.filter(
            Product.name.ilike(f'%{search}%')
        )

    if category:
        query = query.filter(
            Product.category == category
        )

    all_products = query.order_by(Product.id.desc()).all()

    categories = [
        row[0] for row in
        db.session.query(Product.category).distinct().all()
    ]

    return render_template(
        'products.html',
        products=all_products,
        categories=categories,
        search=search,
        selected_category=category
    )


# Add product
@app.route('/add-product', methods=['GET', 'POST'])
def add_product():

    if request.method == 'POST':
        name = request.form['name']
        category = request.form['category']
        price = float(request.form['price'])
        quantity = int(request.form['quantity'])
        description = request.form['description']

        product = Product(
            name=name,
            category=category,
            price=price,
            quantity=quantity,
            description=description
        )

        db.session.add(product)
        db.session.commit()

        flash('Product added successfully!', 'success')
        return redirect(url_for('products'))

    return render_template('add_product.html')


# Edit product
@app.route('/edit-product/<int:id>', methods=['GET', 'POST'])
def edit_product(id):

    product = Product.query.get_or_404(id)

    if request.method == 'POST':
        product.name = request.form['name']
        product.category = request.form['category']
        product.price = float(request.form['price'])
        product.quantity = int(request.form['quantity'])
        product.description = request.form['description']

        db.session.commit()

        flash('Product updated successfully!', 'success')
        return redirect(url_for('products'))

    return render_template('edit_product.html', product=product)


# Restock Product
@app.route('/restock-product/<int:id>', methods=['GET', 'POST'])
def restock_product(id):

    product = Product.query.get_or_404(id)

    if request.method == 'POST':

        try:
            restock_quantity = int(request.form['quantity'])

            if restock_quantity <= 0:
                flash('Please enter a quantity greater than zero.', 'error')
                return redirect(url_for('restock_product', id=id))

            product.quantity += restock_quantity

            db.session.commit()

            flash(
                f'{product.name} restocked successfully! '
                f'New quantity: {product.quantity}',
                'success'
            )

            return redirect(url_for('products'))

        except ValueError:
            flash('Please enter a valid whole number.', 'error')

    return render_template(
        'restock_product.html',
        product=product
    )


# Delete product
@app.route('/delete-product/<int:id>', methods=['POST'])
def delete_product(id):

    product = Product.query.get_or_404(id)

    db.session.delete(product)
    db.session.commit()

    flash('Product deleted successfully!', 'success')
    return redirect(url_for('products'))


# AI Inventory Insights
@app.route('/ai-insights', methods=['GET', 'POST'])
def ai_insights():
    insights_html = None
    insights = None
    error = None

    if request.method == 'POST':

        products = Product.query.all()

        if not products:
            error = "No products available. Add products first."

        elif not app.config['GROQ_API_KEY']:
            error = "Groq API key is missing. Check your .env file."

        else:
            inventory_data = []

            for product in products:
                inventory_data.append({
                    "name": product.name,
                    "category": product.category,
                    "price": product.price,
                    "quantity": product.quantity
                })

            try:
                client = Groq(
                    api_key=app.config['GROQ_API_KEY']
                )

                response = client.chat.completions.create(
                    model="openai/gpt-oss-120b",
                    
                    messages=[
                        {
                            "role": "system",
                            "content": """
                    You are an intelligent inventory management assistant
                    for IntStock AI.

                    Analyze only the inventory data provided by the user.

                    Generate a professional, concise inventory report.

                    Follow this exact structure:
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        
                    # Inventory Analysis Report

                    ## 1. Stock Overview
                    - Total number of products.
                    - Total available stock units.
                    - Products requiring attention.

                    ## 2. Low Stock Products
                    - List each low-stock product.
                    - Mention its available quantity.
                    - Explain why it needs attention.

                    ## 3. Inventory Value Analysis
                    - Mention important product values.
                    - Use Indian Rupees (₹) for all prices.
                    - Identify products with the highest inventory value.

                    ## 4. Restocking Recommendations
                    - Suggest which products should be restocked first.
                    - Provide practical recommendations.
                    - Keep recommendations realistic.

                    ## 5. Overall Assessment
                    - Give a short summary of the inventory condition.

                    IMPORTANT RULES:

                    1. Use Markdown headings and bullet points.
                    2. Do NOT generate Markdown tables.
                    3. Do NOT leave excessive blank lines.
                    4. Keep the report concise and professional.
                    5. Use ₹ instead of dollars.
                    6. Never invent sales figures, turnover, demand,
                    purchase history or supplier information.
                    7. Do not assume that high inventory value means
                    high sales or high turnover.
                    8. Base every observation on the supplied data.
                    """
                        },
                        {
                            "role": "user",
                            "content": (
                                "Analyze this current inventory:\n"
                                + json.dumps(inventory_data, indent=2)
                            )
                        }
                    ],
                    temperature=0.3,
                    max_tokens=900
                )
                insights = response.choices[0].message.content

                # Normalize excessive blank lines
                insights = re.sub(r'\n{3,}', '\n\n', insights.strip())

                # Convert Markdown to HTML
                converted_html = markdown.markdown(
                    insights,
                    extensions=['nl2br']
                )

                # Sanitize HTML
                allowed_tags = [
                    'h1', 'h2', 'h3', 'h4',
                    'p', 'br', 'strong', 'b',
                    'em', 'i', 'ul', 'ol', 'li',
                    'blockquote', 'code', 'pre', 'hr'
                ]

                insights_html = bleach.clean(
                    converted_html,
                    tags=allowed_tags,
                    strip=True
                )                   

                

            except Exception as e:
                error = f"AI Error: {str(e)}"

    return render_template(
        'ai_insights.html',
        insights=insights,
        insights_html=insights_html,
        error=error
    )



if __name__ == '__main__':
    app.run(debug=True)
