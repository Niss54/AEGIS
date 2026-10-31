"""Restricted arithmetic with dimensional checks. No eval or executable formulas."""
import ast
import math
from decimal import Decimal

UNITS = {'1':{}, 'm':{'length':1}, 'm2':{'length':2}, 'm3':{'length':3},
         't':{'mass':1}, 'tonnes':{'mass':1}, 't/m3':{'mass':1,'length':-3},
         'USD':{'USD':1}, 'USD/m3':{'USD':1,'length':-3}, 'USD/m2':{'USD':1,'length':-2},
         'tCO2e':{'carbon_t':1}, 'gCO2':{'carbon_g':1}, 'kWh':{'energy':1},
         'gCO2/kWh':{'carbon_g':1,'energy':-1}, 'L':{'litres':1}, 'litres':{'litres':1}}

def evaluate_formula(formula, inputs, dependencies, output_unit):
    if len(formula) > 1000 or output_unit not in UNITS:
        raise ValueError('UNSUPPORTED_FORMULA_OR_UNIT')
    env = {}
    for name, value, unit in inputs + dependencies:
        if name in env or not name.isidentifier() or unit not in UNITS or not math.isfinite(value):
            raise ValueError('INVALID_CALCULATION_INPUT')
        env[name] = (Decimal(str(value)), UNITS[unit])
    def run(node):
        if isinstance(node, ast.Name) and node.id in env:
            return env[node.id]
        if isinstance(node, ast.Constant) and type(node.value) in (int,float) and math.isfinite(node.value):
            return Decimal(str(node.value)), {}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v,u = run(node.operand)
            return (-v if isinstance(node.op,ast.USub) else v),u
        if not isinstance(node, ast.BinOp) or not isinstance(node.op, (ast.Add,ast.Sub,ast.Mult,ast.Div)):
            raise ValueError('UNSUPPORTED_FORMULA: use named inputs and + - * / only')
        a,ua = run(node.left); b,ub = run(node.right)
        if isinstance(node.op,(ast.Add,ast.Sub)):
            if ua != ub:
                raise ValueError('UNIT_MISMATCH')
            return (a+b if isinstance(node.op,ast.Add) else a-b),ua
        sign = 1 if isinstance(node.op,ast.Mult) else -1
        u = {key:ua.get(key,0)+sign*ub.get(key,0) for key in ua.keys()|ub.keys()}
        return (a*b if sign==1 else a/b),{k:v for k,v in u.items() if v}
    try:
        value,unit = run(ast.parse(formula,mode='eval').body)
        if unit != UNITS[output_unit] or not math.isfinite(float(value)):
            raise ValueError('UNIT_MISMATCH_OR_NONFINITE_RESULT')
        return float(value)
    except (SyntaxError, ArithmeticError, RecursionError) as exc:
        raise ValueError('INVALID_ARITHMETIC') from exc
