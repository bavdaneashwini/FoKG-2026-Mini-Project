"""Local demonstration of direct RDF triple membership."""
from pathlib import Path
from urllib.parse import urlsplit
from flask import Flask, jsonify, render_template, request
from rdflib import Graph, URIRef

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16384
kg = None

def load_graph(path=ROOT / 'datasets/reference-kg-v3.nt'):
    global kg
    graph = Graph()
    graph.parse(path, format='nt')
    kg = graph

@app.get('/')
def home():
    return render_template('index.html')

@app.get('/api/status')
def status():
    return jsonify(ready=kg is not None, triples=len(kg) if kg is not None else 0)

@app.post('/api/check-fact')
def check_fact():
    if kg is None:
        return jsonify(error='Knowledge graph not loaded'), 503
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected a JSON object'), 400
    terms = []
    for key in ('subject', 'predicate', 'object'):
        value = data.get(key)
        if not isinstance(value, str):
            return jsonify(error=f'{key} must be a URI'), 400
        value = value.strip()
        try:
            parsed = urlsplit(value)
            valid = parsed.scheme in ('http', 'https') and bool(parsed.netloc)
        except ValueError:
            valid = False
        if not valid or any(c.isspace() or c in '<>"{}|\\^`' for c in value):
            return jsonify(error=f'{key} must be a valid HTTP(S) URI'), 400
        terms.append(URIRef(value))
    found = tuple(terms) in kg
    return jsonify(found=found, membership_score=int(found), message='Supported by reference KG' if found else 'Not found in reference KG; truth remains unknown')

if __name__ == '__main__':
    print('Loading enriched reference KG...')
    load_graph()
    print(f'Loaded {len(kg):,} triples')
    app.run(host='127.0.0.1', port=8000, debug=False)
