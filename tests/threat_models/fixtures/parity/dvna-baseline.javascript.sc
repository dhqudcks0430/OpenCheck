importCpg("/var/tmp/opencheck/dvna/cpg.bin")
val src = cpg.call.code(".*(req\\.body|req\\.query|req\\.params).*").l
println("SRCN|"+src.size)
val snk0 = cpg.call.name("exec").l
val fl0 = snk0.argument.reachableByFlows(src.iterator).l
fl0.foreach{ f => val e=f.elements.last; println("FINDING|CWE-78|command-injection|"+e.location.filename+":"+e.lineNumber.getOrElse(-1)+"|"+e.code.take(40)) }
val snk1 = cpg.call.name("query").l
val fl1 = snk1.argument.reachableByFlows(src.iterator).l
fl1.foreach{ f => val e=f.elements.last; println("FINDING|CWE-89|sql-injection|"+e.location.filename+":"+e.lineNumber.getOrElse(-1)+"|"+e.code.take(40)) }
val snk2 = cpg.call.name("eval").l
val fl2 = snk2.argument.reachableByFlows(src.iterator).l
fl2.foreach{ f => val e=f.elements.last; println("FINDING|CWE-94|code-injection|"+e.location.filename+":"+e.lineNumber.getOrElse(-1)+"|"+e.code.take(40)) }
val d = cpg.call.name("require").argument.reachableByFlows(src.iterator).l
d.foreach{ f => val e=f.elements.last; println("DISPATCH|CWE-94/reflective|dynamic-dispatch|"+e.location.filename+":"+e.lineNumber.getOrElse(-1)+"|"+e.code.take(40)) }