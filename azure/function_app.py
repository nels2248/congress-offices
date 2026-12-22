import azure.functions as func
from district_offices import bp as district_offices_bp

app = func.FunctionApp()
app.register_functions(district_offices_bp)
