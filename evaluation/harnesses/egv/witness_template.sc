// EGV witness template (spec §4.2); placeholders __X__ are filled by witness.build_script.
import io.shiftleft.codepropertygraph.generated.nodes._
import scala.concurrent.{Await, Future}
import scala.concurrent.duration._
import scala.concurrent.ExecutionContext.Implicits.global

case class C(id: String, file: String, line: Int, callee: String, argIdx: Int, argName: String, sinkCode: String,
             fn: String, srcFile: String, srcKind: String, srcText: String, wantPattern: Boolean, followCallee: String)

def esc(s: String): String = {
  val sb = new StringBuilder
  s.foreach {
    case '"' => sb.append("\\\""); case '\\' => sb.append("\\\\"); case '\n' => sb.append("\\n")
    case '\r' => sb.append("\\r"); case '\t' => sb.append("\\t")
    case c if c < ' ' => sb.append(f"\\u${c.toInt}%04x")
    case c => sb.append(c)
  }
  sb.toString
}
def q(s: String): String = "\"" + esc(s) + "\""
def norm(s: String): String = s.replaceAll("\\s+", "").replace("'", "\"")
def ext(c: Call): Boolean = !c.callee.l.exists(m => !m.isExternal)
def lineOf(n: CfgNode): Int = n.lineNumber.map(_.toInt).getOrElse(-1)

importCpg(__CPG__)
val claims: List[C] = List(__CLAIMS__)
val followSinks = Set(__FOLLOW_SINKS__)

def literalCandidates(file: String, method: Method, code: String, depth: Int): List[String] = {
  if (depth > 3) Nil
  else if (code.startsWith("\"") || code.startsWith("'") || code.matches("^[rRbBuU]{1,2}[\"'].*")) List(code)
  else if (code.matches("^[A-Za-z_][A-Za-z0-9_]*$")) {
    val local = method.assignment.l.filter(_.target.code == code).map(_.source)
    val module = cpg.method.filter(_.filename == file).name("<module>").assignment.l.filter(_.target.code == code).map(_.source)
    (local ++ module).flatMap { src =>
      src match {
        case c: Call if c.name == "compile" => c.argument.l.filter(_.argumentIndex == 1).flatMap(a => literalCandidates(file, method, a.code, depth + 1))
        case other => literalCandidates(file, method, other.code, depth + 1)
      }
    }
  } else Nil
}

def evalClaim(c: C): String = {
  val sinkCalls = cpg.call.name(c.callee).filter(_.method.filename == c.file)
    .filter(x => math.abs(lineOf(x) - c.line) <= __SLACK__).l.sortBy(x => (math.abs(lineOf(x) - c.line), x.code))
  if (sinkCalls.isEmpty) return s"""{"id":${q(c.id)},"status":"SINK_UNRESOLVED"}"""
  val best = sinkCalls.takeWhile(x => math.abs(lineOf(x) - c.line) == math.abs(lineOf(sinkCalls.head) - c.line))
  val chosen = if (best.size == 1) best else best.filter(x => norm(x.code) == norm(c.sinkCode))
  if (chosen.size != 1) return s"""{"id":${q(c.id)},"status":"SINK_AMBIGUOUS","detail":${q(best.map(_.code).mkString(" || ").take(300))}}"""
  val sc = chosen.head
  val args = sc.argument.l.sortBy(_.argumentIndex)
  val argCodes = args.map(a => q(a.code)).mkString(",")
  val methods = cpg.method.name(c.fn).filter(_.filename == c.srcFile).l
  val src: List[CfgNode] =
    if (c.srcKind == "PARAM") methods.flatMap(_.parameter.name(c.srcText).l)
    else {
      val t = norm(c.srcText)
      methods.flatMap(m => m.ast.isCall.l.filter(x => norm(x.code) == t) ++ m.ast.isIdentifier.l.filter(x => norm(x.code) == t))
    }
  val patternCodes =
    if (!c.wantPattern) Nil
    else {
      val m = sc.method
      val recv = args.find(_.argumentIndex == 0).map(_.code).getOrElse("")
      val direct = if (recv == "re" || recv.isEmpty) args.filter(_.argumentIndex == 1).map(_.code) else Nil
      val viaRecv = if (recv.nonEmpty && recv != "re") List(recv) else Nil
      (direct ++ viaRecv).flatMap(code => literalCandidates(c.file, m, code, 0)).distinct
    }
  val flagCodes = args.map(_.code).filter(_.matches(".*\\bre\\.[A-Z]+.*"))
  // regex identity (spec §4.3 r4): receiver is the stdlib `re` module, or a name bound to `re.compile(...)`
  val regexForm: String =
    if (!c.wantPattern) "na"
    else {
      val recv = args.find(_.argumentIndex == 0).map(_.code).getOrElse("")
      val m = sc.method
      val binds = (m.assignment.l ++ cpg.method.filter(_.filename == c.file).name("<module>").assignment.l).filter(_.target.code == recv)
      val compiled = recv.nonEmpty && recv != "re" && binds.nonEmpty && binds.forall(a => a.source match {
        case k: Call => k.name == "compile" && k.code.startsWith("re.")
        case _ => false
      })
      if (recv == "re") "module" else if (compiled) "compiled" else "unknown"
    }
  val followup: String =
    if (c.followCallee.isEmpty) "null"
    else {
      val exe = cpg.call.filter(x => followSinks.contains(x.name)).argument.reachableByFlows(Iterator.single(sc)).l
      if (exe.nonEmpty) "true" else "false"
    }
  val sinkJson = s"""{"code":${q(sc.code)},"line":${lineOf(sc)},"method":${q(sc.method.name)},"callee_external":${ext(sc)},"arg_codes":[${argCodes}],"pattern_codes":[${patternCodes.map(q).mkString(",")}],"flag_codes":[${flagCodes.map(q).mkString(",")}],"regex_form":${q(regexForm)},"followup_exec":${followup}}"""
  if (src.isEmpty) return s"""{"id":${q(c.id)},"status":"SOURCE_UNRESOLVED","sink_call":${sinkJson}}"""
  def flowsTo(target: List[Expression]) =
    target.reachableByFlows(src.iterator).l.map(_.elements.collect { case n: CfgNode => n })
      .distinctBy(_.map(n => s"${n.method.filename}:${lineOf(n)}:${n.code}").mkString("|"))
      .sortBy(p => (p.size, p.map(n => s"${n.method.filename}:${lineOf(n)}:${n.code}").mkString("|")))
  val roleArgs =
    if (c.argIdx >= 0) args.filter(_.argumentIndex == c.argIdx + 1)
    else if (c.argName.nonEmpty) args.filter(_.argumentName.contains(c.argName))
    else Nil
  val roleSpecified = c.argIdx >= 0 || c.argName.nonEmpty
  val roleFlows = if (roleArgs.nonEmpty) flowsTo(roleArgs) else Nil
  val (status, flows) =
    if (roleFlows.nonEmpty) ("ROLE_FLOW", roleFlows)
    else {
      val other = flowsTo(args.filter(a => a.argumentIndex >= 1 && !roleArgs.contains(a)))
      if (other.nonEmpty) (if (roleSpecified) "OTHER_ARG_FLOW" else "UNSPECIFIED_ARG_FLOW", other) else ("NO_FLOW", Nil)
    }
  val path = flows.headOption.getOrElse(Nil).map(n =>
    s"""{"file":${q(n.method.filename)},"line":${lineOf(n)},"method":${q(n.method.name)},"code":${q(n.code)}}""").mkString(",")
  s"""{"id":${q(c.id)},"status":"${status}","n_paths":${flows.size},"path":[${path}],"sink_call":${sinkJson}}"""
}

claims.foreach { c =>
  val line =
    try Await.result(Future(evalClaim(c)), __TIMEOUT__.seconds)
    catch { case e: Throwable => s"""{"id":${q(c.id)},"status":"QUERY_FAILED","detail":${q(e.getClass.getSimpleName + ": " + String.valueOf(e.getMessage).take(200))}}""" }
  println("__PREFIX__" + line)
}
