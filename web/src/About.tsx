const GPL_NOTICE = `Copyright (C) Paul Falstad and Iain Sharp

This file is part of CircuitJS1.

CircuitJS1 is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 2 of the License, or
(at your option) any later version.

CircuitJS1 is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with CircuitJS1.  If not, see <http://www.gnu.org/licenses/>.`

export function About() {
  const source = `${__CJS_REPO__}/tree/${__CJS_COMMIT__}`
  return (
    <section className="about">
      <h2>Licenses</h2>
      <pre>{GPL_NOTICE}</pre>
      <p>
        Source: <a href={source}>{__CJS_REPO__}</a> at commit <code>{__CJS_COMMIT__.slice(0, 7)}</code>.
        Full license text: <a href="/circuitjs/COPYING.txt">COPYING.txt</a>.
      </p>
      <p>Changes: one patch removing a third-party Dropbox script.</p>
    </section>
  )
}
