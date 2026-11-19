importCpg("/var/tmp/opencheck/dvna/cpg.bin")
def ocClean(s: String): String = s.replace("\n", " ").replace("\r", " ").replace("|", " ")
val src0 = cpg.call.code(".*(req\\.body|req\\.query|req\\.params|req\\.files).*").l
println("SRCN|0|"+src0.size)
val snk0 = cpg.call.name("exec").l
val fl0 = snk0.argument.reachableByFlows(src0.iterator).l
fl0.zipWithIndex.foreach{ case (f, fi) => f.elements.zipWithIndex.foreach{ case (e, hi) => println("FLOWHOP|command-injection|"+fi+"|"+hi+"|"+ocClean(e.location.filename)+"|"+e.lineNumber.getOrElse(-1)+"|"+ocClean(e.code).take(80)) } }
val snk1 = cpg.call.name("query").l
val fl1 = snk1.argument.reachableByFlows(src0.iterator).l
fl1.zipWithIndex.foreach{ case (f, fi) => f.elements.zipWithIndex.foreach{ case (e, hi) => println("FLOWHOP|sql-injection|"+fi+"|"+hi+"|"+ocClean(e.location.filename)+"|"+e.lineNumber.getOrElse(-1)+"|"+ocClean(e.code).take(80)) } }
val snk2 = cpg.call.name("eval").l
val fl2 = snk2.argument.reachableByFlows(src0.iterator).l
fl2.zipWithIndex.foreach{ case (f, fi) => f.elements.zipWithIndex.foreach{ case (e, hi) => println("FLOWHOP|code-injection|"+fi+"|"+hi+"|"+ocClean(e.location.filename)+"|"+e.lineNumber.getOrElse(-1)+"|"+ocClean(e.code).take(80)) } }
val snk3 = cpg.call.name("unserialize").l
val fl3 = snk3.argument.reachableByFlows(src0.iterator).l
fl3.zipWithIndex.foreach{ case (f, fi) => f.elements.zipWithIndex.foreach{ case (e, hi) => println("FLOWHOP|insecure-deserialization|"+fi+"|"+hi+"|"+ocClean(e.location.filename)+"|"+e.lineNumber.getOrElse(-1)+"|"+ocClean(e.code).take(80)) } }
val snk4 = cpg.call.name("redirect").l
val fl4 = snk4.argument.reachableByFlows(src0.iterator).l
fl4.zipWithIndex.foreach{ case (f, fi) => f.elements.zipWithIndex.foreach{ case (e, hi) => println("FLOWHOP|open-redirect|"+fi+"|"+hi+"|"+ocClean(e.location.filename)+"|"+e.lineNumber.getOrElse(-1)+"|"+ocClean(e.code).take(80)) } }
val snk5 = cpg.call.name("require").l
val fl5 = snk5.argument.reachableByFlows(src0.iterator).l
fl5.zipWithIndex.foreach{ case (f, fi) => f.elements.zipWithIndex.foreach{ case (e, hi) => println("FLOWHOP|dynamic-dispatch|"+fi+"|"+hi+"|"+ocClean(e.location.filename)+"|"+e.lineNumber.getOrElse(-1)+"|"+ocClean(e.code).take(80)) } }