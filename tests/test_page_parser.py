"""page_parser: a task page (Asciidoctor HTML) read as a procedure. The pages here are small made-up pages with the same structure."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import page_parser as pp  # noqa: E402

PAGE = '''<html><body><article><h1>Configure the thing manually</h1>
<div class="paragraph"><p>You can configure the thing for a node.</p></div>
<div class="sect1"><h2 id="a">Configure it</h2><div class="sectionbody">
<div class="paragraph"><div class="title">Before you begin</div><p>The cluster must be healthy.</p></div>
<div class="paragraph"><div class="title">About this task</div><p>Do this on each node.</p></div>
<div class="olist arabic"><div class="title">Steps</div><ol class="arabic">
<li><p>Configure the node by using the <code>system thing modify</code> command.</p>
<div class="admonitionblock caution"><table><tr><td class="icon">C</td><td class="content">Do not run this during an upgrade.</td></tr></table></div></li>
<li><p>Show the result:</p><div class="listingblock"><div class="content"><pre>cluster1::&gt; system thing show
Node  Status
----  ------
n1    ok</pre></div></div></li>
<li><p>See <a href="../x/y.html">Other page</a>.</p></li>
</ol></div></div></div></article></body></html>'''


class Parser(unittest.TestCase):
    def test_reads_steps_commands_notes_and_the_parts_around_them(self):
        r = pp.parse(PAGE)
        self.assertEqual(r['title'], 'Configure the thing manually')
        self.assertEqual(r['stepCount'], 3)
        s = r['sections'][0]
        self.assertEqual(s['before'], ['The cluster must be healthy.'])
        self.assertEqual(s['about'], ['Do this on each node.'])
        self.assertEqual(s['steps'][0]['commands'], ['system thing modify'])
        self.assertEqual(s['steps'][0]['notes'], [{'kind': 'warning', 'text': 'Do not run this during an upgrade.'}])
        self.assertEqual(s['steps'][1]['commands'], ['system thing show'])    # the prompt line is a command, the sample output is not
        self.assertEqual(s['steps'][2]['links'][0]['href'], '../x/y.html')
        self.assertEqual(r['commands'], ['system thing modify', 'system thing show'])

    def test_a_page_without_ordered_steps_is_not_a_procedure(self):
        r = pp.parse('<html><body><article><h1>About the thing</h1><div class="paragraph"><p>It is a thing.</p></div></article></body></html>')
        self.assertEqual(r['stepCount'], 0)


if __name__ == '__main__':
    unittest.main()
