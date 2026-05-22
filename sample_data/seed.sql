-- Synthetic enterprise sales data for development

DROP TABLE IF EXISTS sales;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS regions;

CREATE TABLE regions (
    region_id SERIAL PRIMARY KEY,
    region_name VARCHAR(50) NOT NULL,
    continent VARCHAR(30) NOT NULL
);

CREATE TABLE products (
    product_id SERIAL PRIMARY KEY,
    product_name VARCHAR(100) NOT NULL,
    category VARCHAR(50) NOT NULL,
    unit_price NUMERIC(10,2) NOT NULL
);

CREATE TABLE sales (
    sale_id SERIAL PRIMARY KEY,
    region_id INT REFERENCES regions(region_id),
    product_id INT REFERENCES products(product_id),
    quarter VARCHAR(10) NOT NULL,
    year INT NOT NULL,
    units_sold INT NOT NULL,
    revenue NUMERIC(12,2) NOT NULL
);

INSERT INTO regions (region_name, continent) VALUES
('Japan', 'Asia'), ('Singapore', 'Asia'), ('India', 'Asia'),
('Germany', 'Europe'), ('UK', 'Europe'),
('USA', 'North America'), ('Brazil', 'South America');

INSERT INTO products (product_name, category, unit_price) VALUES
('Enterprise CRM Suite', 'Software', 12000.00),
('Cloud Storage 1TB',    'Cloud',    400.00),
('AI Analytics Module',  'Software', 8500.00),
('Security Add-on',      'Security', 2200.00);

INSERT INTO sales (region_id, product_id, quarter, year, units_sold, revenue) VALUES
(1, 1, 'Q2', 2025, 320, 3840000), (1, 1, 'Q3', 2025, 280, 3360000),
(1, 2, 'Q2', 2025, 1200, 480000), (1, 2, 'Q3', 2025, 1050, 420000),
(2, 1, 'Q2', 2025, 180, 2160000), (2, 1, 'Q3', 2025, 140, 1680000),
(2, 3, 'Q2', 2025, 90,  765000),  (2, 3, 'Q3', 2025, 65,  552500),
(3, 1, 'Q2', 2025, 240, 2880000), (3, 1, 'Q3', 2025, 260, 3120000),
(4, 1, 'Q2', 2025, 410, 4920000), (4, 1, 'Q3', 2025, 430, 5160000),
(5, 3, 'Q2', 2025, 130, 1105000), (5, 3, 'Q3', 2025, 140, 1190000),
(6, 1, 'Q2', 2025, 580, 6960000), (6, 1, 'Q3', 2025, 620, 7440000),
(7, 2, 'Q2', 2025, 800, 320000),  (7, 2, 'Q3', 2025, 760, 304000);
