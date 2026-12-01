"""Active IQ API documentation from Apollo GraphOS Studio, in the documentation mirror.

    python tools/schema_docs.py        rebuild the pages from the kept schema (data/aiq_schema.graphql)

The public schema reference on Apollo GraphOS Studio (variant ActiveIQ-Graph-Prd-API / current) is what tools/aiq_schema_watch.py already keeps and scans every week:
565 types with a description on nearly every field. This turns each type, enum and input into a searchable page of the documentation mirror (section "aiq-graphql"), and
each query and mutation into a page with its arguments and return type, so the finder, the procedure drafter and a person all search the Active IQ API text in the same
place as the docs.netapp.com pages. No request is made (the schema is already on the machine, read offline), so nothing here can be refused by a site. Each page keeps
the address of the Studio reference (the "url") and a parsed record (fields, arguments, deprecations) in the same shape as a task page, with no steps.

The text is the vendor's descriptions as published; pages are a private working copy in data/docs_mirror.db and are never quoted in a deliverable.
"""
import json
import os
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import vendor_path  # noqa: F401  (the graphql-core copy shipped in vendor/)
except ImportError:
    pass
import docs_mirror as dm  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SECTION = 'aiq-graphql'
STUDIO = 'https://studio.apollographql.com/public/ActiveIQ-Graph-Prd-API/variant/current/schema/reference'


def _type_name(t):
    return str(t)


def _page_for(kind, name, desc, rows):
    """(title, text, record) for one type: the description, then one line per field, argument or enum value."""
    head = f'{kind} {name}'
    lines = [f'# {head} (Active IQ GraphQL API)', '', desc or '']
    for r in rows:
        line = f"{r['name']}" + (f": {r['type']}" if r.get('type') else '') + (' [deprecated: ' + r['deprecated'] + ']' if r.get('deprecated') else '')
        lines.append('')
        lines.append(line)
        if r.get('description'):
            lines.append(r['description'])
        for a in r.get('args') or []:
            lines.append(f"  argument {a['name']}: {a['type']}" + (f" - {a['description']}" if a.get('description') else ''))
    return head, '\n'.join(lines).strip(), {'kind': kind, 'name': name, 'description': desc or '', 'fields': rows, 'stepCount': 0, 'sections': [], 'commands': []}


def pages(schema_path):
    from graphql import build_schema, is_object_type, is_interface_type, is_input_object_type, is_enum_type
    with open(schema_path, encoding='utf-8') as fh:
        schema = build_schema(fh.read())
    out = []
    for name, t in sorted(schema.type_map.items()):
        if name.startswith('__') or name in ('String', 'Int', 'Float', 'Boolean', 'ID'):
            continue
        rows = []
        if is_object_type(t) or is_interface_type(t):
            kind = 'Query' if name == schema.query_type.name else 'Mutation' if schema.mutation_type and name == schema.mutation_type.name else 'Interface' if is_interface_type(t) else 'Type'
            for fn, f in t.fields.items():
                rows.append({'name': fn, 'type': _type_name(f.type), 'description': f.description or '', 'deprecated': f.deprecation_reason or '',
                             'args': [{'name': an, 'type': _type_name(a.type), 'description': a.description or ''} for an, a in f.args.items()]})
        elif is_input_object_type(t):
            kind = 'Input'
            rows = [{'name': fn, 'type': _type_name(f.type), 'description': f.description or '', 'deprecated': ''} for fn, f in t.fields.items()]
        elif is_enum_type(t):
            kind = 'Enum'
            rows = [{'name': vn, 'type': '', 'description': v.description or '', 'deprecated': v.deprecation_reason or ''} for vn, v in t.values.items()]
        else:
            kind = 'Scalar'
        out.append((name,) + _page_for(kind, name, t.description, rows))
    return out


def build(base_dir=ROOT, schema_path=None):
    """Write the pages into the mirror; returns the number of pages."""
    schema_path = schema_path or os.path.join(base_dir, 'data', 'aiq_schema.graphql')
    if not os.path.exists(schema_path):
        return 0
    con = dm.connect(base_dir)
    n = 0
    now = dm._now()
    con.execute('delete from fts_rowid where url in (select url from pages where section = ?)', (SECTION,))
    con.execute('delete from pages_fts where section = ?', (SECTION,))   # one pass: the address column is not indexed, a delete per page would read the whole table each time
    for name, title, text, rec in pages(schema_path):
        url = f'{STUDIO}/{name}'
        con.execute('insert or replace into pages(url, section, page, lastmod, fetched_at, title, bytes, status, fails, body, struct) values (?,?,?,?,?,?,?,?,0,?,?)',
                    (url, SECTION, name, now[:10], now, title + ' (Active IQ GraphQL API)', len(text), 'ok', zlib.compress(text.encode('utf-8'), 6), zlib.compress(json.dumps(rec, ensure_ascii=False).encode('utf-8'), 6)))
        dm.fts_insert(con, title + ' Active IQ GraphQL API', text, url, SECTION)
        n += 1
    con.commit()
    con.close()
    return n


if __name__ == '__main__':
    print(f'{build()} Active IQ API page(s) written to the documentation mirror')
