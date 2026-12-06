# CircuitJS1 notice

Circuit Sketcher serves CircuitJS1 as a separate program in an iframe. Circuit Sketcher's own code is MIT licensed and talks to CircuitJS1 only through its JavaScript API.

CircuitJS1 is licensed under the GNU General Public License, version 2 or later. The full license text is `COPYING.txt`, shipped next to the build.

```
Copyright (C) Paul Falstad and Iain Sharp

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
along with CircuitJS1.  If not, see <http://www.gnu.org/licenses/>.
```

## Source

- Upstream: https://github.com/pfalstad/circuitjs1
- Commit built: [602b43ac2c3b17ca7afcd6a2649ead84bec6054f](https://github.com/pfalstad/circuitjs1/tree/602b43ac2c3b17ca7afcd6a2649ead84bec6054f). The repository has no release tags, so the newest commit on `master` at the time was pinned.

## Changes

One patch, `remove-dropbox.patch`: it removes the third-party Dropbox `<script>` tag from `ts/circuitjs.html`, so the page loads nothing from other hosts. Nothing else is changed.
