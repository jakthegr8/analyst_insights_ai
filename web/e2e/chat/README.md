End-to-end tests of the chat view and of the switch between the two views
(docs/specs/09-web-ui.md, "The two views"). Import `test` and `expect` from `../support/app`.
The classic view is switched off, so the three tests of the switch wait (`CLASSIC_VIEW`).

They run on the real server and the fakes, signed in through `/dev/login` (`openChat`). The
server takes 10 questions a minute for each user. These tests ask 5 questions as p01, 4 as p02
and 3 as p04. With the tests of `e2e/ask` and `e2e/reports`, that is 10 for p01, 9 for p02 and
10 for p04.

`structure.spec.ts` opens no browser. It reads the code and checks that a view does not use the
other view: delete it with the view that goes.
