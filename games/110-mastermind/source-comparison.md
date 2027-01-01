# Source comparison

`source/mastermind.bas` is based on
`source/mastermind.upstream.bas`, downloaded from
[`coding-horror/basic-computer-games/60_Mastermind/mastermind.bas`](https://github.com/coding-horror/basic-computer-games/blob/main/60_Mastermind/mastermind.bas).

The local runnable listing adds one trailing space inside the line 280 string:
`PRINT "ROUND NUMBER ";R;"----"`. This preserves the book's displayed
`ROUND NUMBER  1 ----` output when combined with Microsoft BASIC's leading
space for positive numeric values. The upstream file has
`PRINT "ROUND NUMBER";R;"----"` and is retained unchanged for provenance.

The printed-book pages are in [`scan/Master Mind.pdf`](<scan/Master Mind.pdf>). The PDF has
been checked for a valid PDF signature and end-of-file marker. The line-280
spacing difference above is recorded from the book's displayed output; a
complete page-level transcription comparison remains pending.
