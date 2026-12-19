using System;
using System.IO;
using System.Collections.Generic;
using System.Collections;
using System.Diagnostics;
using System.Linq;
using System.Globalization;
using System.Reflection;
using System.Text;
using System.Runtime.Serialization;
using System.Web.Script.Serialization;
using System.Security.Cryptography;
using UnityPlugin;
using SB3Utility;
using UObject = UnityPlugin.Object;

namespace OpenKK {
internal static class Agent {
  static readonly JavaScriptSerializer json = new JavaScriptSerializer {MaxJsonLength=134217728, RecursionLimit=64};
  static readonly List<string> messages=new List<string>();
  static readonly List<string> faults=new List<string>();
  static string home=AppDomain.CurrentDomain.BaseDirectory;
  static string pluginDir=Path.Combine(home,"plugins");
  static ScriptMain script;
  static void Require(bool flag,string msg) { if(!flag) throw new InvalidOperationException(msg); }
  static string Hash(string path) {
    using(var sha=SHA256.Create()) using(var stream=File.OpenRead(path)) return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","");
  }
  static string Digest(byte[] bytes){
    if(bytes==null)return null;
    using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","");
  }
  static string SkinDigest(UnityPlugin.Mesh m){
    using(var ms=new MemoryStream())using(var w=new BinaryWriter(ms)){
      if(m.m_BindPose!=null)foreach(var v in m.m_BindPose){
        w.Write(v.M11);w.Write(v.M12);w.Write(v.M13);w.Write(v.M14);
        w.Write(v.M21);w.Write(v.M22);w.Write(v.M23);w.Write(v.M24);
        w.Write(v.M31);w.Write(v.M32);w.Write(v.M33);w.Write(v.M34);
        w.Write(v.M41);w.Write(v.M42);w.Write(v.M43);w.Write(v.M44);
      }
      if(m.m_BoneNameHashes!=null)foreach(var h in m.m_BoneNameHashes)w.Write(h);
      if(m.m_Skin!=null)foreach(var v in m.m_Skin){
        foreach(var i in v.boneIndex)w.Write(i);foreach(var x in v.weight)w.Write(x);
      }
      w.Flush();return Digest(ms.ToArray());
    }
  }
  static void Load(bool gui) {
    if(script!=null)return;
    script=new ScriptMain();
    foreach(string name in new[]{"SB3UtilityPlugins.dll","UnityPlugin.dll","NIFPlugin.dll"}) {
      script.LoadPlugin(Path.Combine(pluginDir,name));
      Require(PluginManager.Plugins.ContainsKey(name.ToLowerInvariant()),"Plugin registration failed: "+name);
    }
    if(gui)PluginManager.RegisterFunctions(Assembly.LoadFrom(Path.Combine(home,"SB3UtilityGUI.exe")));
  }
  static object Catalog(bool gui) {
    Load(gui);
    var funcs=PluginManager.Functions.SelectMany(k=>k.Value)
      .OrderBy(f=>f.Type.FullName).ThenBy(f=>f.Name).ThenBy(f=>f.ParameterString)
      .Select(f=>new{assembly=f.Type.Assembly.GetName().Name,type=f.Type.FullName,method=f.Name,
        kind=f.Method.IsConstructor?"constructor":f.Method.IsStatic?"static":"instance",returns=f.Return,
        parameters=f.Parameters.Select(p=>new{name=p.Name,type=p.ParameterType.ToString(),optional=p.IsOptional,byRef=p.ParameterType.IsByRef,defaultVar=p.Position==f.DefaultVarPos,defaultValue=p.IsOptional?Convert.ToString(p.DefaultValue,CultureInfo.InvariantCulture):null}).ToArray()}).ToArray();
    return new{methodCount=funcs.Length,uniqueNames=PluginManager.Functions.Count,modules=PluginManager.Plugins.ToDictionary(p=>p.Key,p=>p.Value.Item2.Count),openers=PluginManager.OpensFile, tools=PluginManager.Tools, methods=funcs};
  }
  sealed class RefInfo{public string field;public int file;public long id;}
  static List<RefInfo> Pointers(UType t,string path,List<RefInfo> result,int depth=0){
    if(t==null || depth>40)return result;
    var p=t as UPPtr;
    if(p!=null){ if(p.Value!=null)result.Add(new RefInfo{field=path,file=p.Value.m_FileID,id=p.Value.m_PathID});return result;}
    var a=t as Uarray;
    if(a!=null){
      if(a.Value!=null&&a.Value.Length>0 && (a.Value[0] is UPPtr || a.Value[0] is UClass || a.Value[0] is Uarray))
        for(int i=0;i<a.Value.Length;i++)Pointers(a.Value[i],path+"["+i+"]",result,depth+1);
      return result;
    }
    if(t.Members!=null)foreach(var child in t.Members)Pointers(child,path.Length==0?child.Name:path+"."+child.Name,result,depth+1);
    return result;
  }
  static object Inspect(string path,bool details,params string[] required) {
    path=Path.GetFullPath(path);
    Require(File.Exists(path),"Missing bundle "+path);
    string sha=Hash(path);
    var matched=new List<object>();
    var scripts=new Dictionary<long,string>();var scriptDetails=new List<object>();
    var transforms=new List<object>();var objects=new List<object>();var meshFilters=new List<object>();
    var containers=new List<object>();var renderers=new List<object>();var monos=new List<object>();
    var meshes=new List<object>();var materials=new List<object>();var images=new List<object>();
    var idset=new HashSet<long>();var byType=new SortedDictionary<string,int>();
    var errors=new List<string>();var warnings=new List<string>();var assets=details?new List<object>():null;
    string cab,bundleName;
    long mainAsset=0;
    int cabinetCount=0;
    int preloadCount=0;
    int count;
    using(var ed=new Unity3dEditor(new UnityParser(path))) {
      var parser=ed.Parser;var c=parser.Cabinet;
      cab=parser.Name;count=c.Components.Count;
      Require(c.Bundle!=null,"No AssetBundle directory in active cabinet");
      bundleName=c.Bundle.m_AssetBundleName;
      mainAsset=c.Bundle.m_MainAsset.asset.m_PathID;
      preloadCount=c.Bundle.m_PreloadTable.Count;
      cabinetCount=parser.FileInfos==null?1:parser.FileInfos.Count(x=>x.Type==4);
      if(cabinetCount>1)warnings.Add("Only the active cabinet was inspected: "+cab);
      var names=ed.GetAssetNames(false);
      var nameById=new Dictionary<long,string>();
      var classById=new Dictionary<long,string>();
      for(int i=0;i<count;i++) {
        var obj=c.Components[i];
        string cls=obj.classID().ToString();
        if(!byType.ContainsKey(cls))byType[cls]=0;
        byType[cls]++;
        if(obj.pathID==0||!idset.Add(obj.pathID))errors.Add("Zero or duplicate pathID at "+i);
        nameById[obj.pathID]=names[i];classById[obj.pathID]=cls;
        if(obj.classID()==UnityClassID.MonoScript){
          var ms=(MonoScript)ed.LoadWhenNeeded(i);
          scripts[obj.pathID]=ms.m_ClassName;
          scriptDetails.Add(new{id=obj.pathID,name=ms.m_Name,type=ms.m_ClassName,ns=ms.m_Namespace,assembly=ms.m_AssemblyName});
        }
        if(details)assets.Add(new{index=i,id=obj.pathID,cls=cls,name=names[i]});
      }
      if(mainAsset!=0&&c.Bundle.m_MainAsset.asset.m_FileID==0&&!idset.Contains(mainAsset))errors.Add("Unresolved main asset "+mainAsset);
      int invalidPreloads=c.Bundle.m_PreloadTable.Count(p=>p.m_FileID==0&&p.m_PathID!=0&&!idset.Contains(p.m_PathID));
      if(invalidPreloads!=0)errors.Add("Unresolved local preload entries: "+invalidPreloads);
      foreach(var pair in c.Bundle.m_Container){
        var info=pair.Value;
        long id=info.asset.m_PathID;
        int file=info.asset.m_FileID;
        if(file==0&&!idset.Contains(id))errors.Add("Unresolved container "+pair.Key+" -> "+id);
        if(info.preloadIndex<0||info.preloadSize<0||(long)info.preloadIndex+info.preloadSize>c.Bundle.m_PreloadTable.Count)errors.Add("Invalid preload slice "+pair.Key);
        var entry=new{key=pair.Key,id=id,file=file,name=nameById.ContainsKey(id)?nameById[id]:null,
          cls=classById.ContainsKey(id)?classById[id]:null,preload=info.preloadSize,preloadIndex=info.preloadIndex,
          preloadRefs=details?c.Bundle.m_PreloadTable.Skip(info.preloadIndex).Take(info.preloadSize).Select(p=>new{file=p.m_FileID,id=p.m_PathID}).ToArray():null};
        containers.Add(entry);
        if(required.Contains(pair.Key,StringComparer.OrdinalIgnoreCase))matched.Add(new{key=entry.key,id=id,name=entry.name,cls=entry.cls,preload=info.preloadSize});
      }
      foreach(var key in required){
        var matches=c.Bundle.m_Container.Count(p=>string.Equals(p.Key,key,StringComparison.OrdinalIgnoreCase));
        if(matches==0)errors.Add("Required container not found: "+key);
        else if(matches>1)warnings.Add("Multiple entries for requested container: "+key);
      }
      for(int i=0;i<count;i++) {
        var obj=c.Components[i];var cls=obj.classID();var id=obj.pathID;
        try {
          if(details&&cls==UnityClassID.GameObject){
            var g=(GameObject)ed.LoadWhenNeeded(i);
            var ids=g.m_Component.Select(x=>x.Value.m_PathID).ToArray();
            if(g.m_Component.Any(x=>x.Value.m_FileID==0&&x.Value.m_PathID!=0&&!idset.Contains(x.Value.m_PathID)))errors.Add("Unresolved component on "+id);
            objects.Add(new{id=id,name=g.m_Name,active=g.m_isActive,layer=g.m_Layer,components=ids});
          }else if(cls==UnityClassID.MeshFilter){
            var f=(MeshFilter)ed.LoadWhenNeeded(i);
            meshFilters.Add(new{id=id,gameObject=f.m_GameObject.m_PathID,mesh=f.m_Mesh.m_PathID,file=f.m_Mesh.m_FileID});
          }else if(cls==UnityClassID.SkinnedMeshRenderer || cls==UnityClassID.MeshRenderer) {
            var r=(UnityPlugin.Renderer)ed.LoadWhenNeeded(i);
            long go=((LinkedByGameObject)r).m_GameObject.m_PathID;
            var s=r as SkinnedMeshRenderer;
            long[] bones=s==null?new long[0]:s.m_Bones.Select(p=>p.m_PathID).ToArray();
            long root=s==null?0:s.m_RootBone.m_PathID;
            long mesh=s==null?0:s.m_Mesh.m_PathID;
            if(!idset.Contains(go))errors.Add("Unresolved renderer GO "+id);
            if(s!=null && s.m_Mesh.m_FileID==0 && !idset.Contains(mesh))errors.Add("Unresolved skinned mesh "+id);
            int missing=bones.Count(b=>!idset.Contains(b));
            if(missing!=0)warnings.Add("Renderer "+id+" has "+missing+" unresolved bone entries");
            var mats=r.m_Materials.Select(m=>m.m_PathID).ToArray();
            if(r.m_Materials.Any(m=>m.m_FileID==0&&m.m_PathID!=0&&!idset.Contains(m.m_PathID)))errors.Add("Unresolved local material "+id);
            renderers.Add(new{id=id,name=nameById[go],gameObject=go,mesh=mesh,root=root,materials=mats,boneCount=bones.Length,unresolvedBones=missing,bones=details?bones:null});
          } else if(cls==UnityClassID.Mesh){
            var m=(UnityPlugin.Mesh)ed.LoadWhenNeeded(i);
            int vertices=checked((int)m.m_VertexData.m_VertexCount);
            int faces=m.m_SubMeshes.Sum(x=>(int)x.indexCount/3);
            int skin=m.m_Skin==null?0:m.m_Skin.Count;
            int bind=m.m_BindPose==null?0:m.m_BindPose.Count;
            int invalid=0,irregular=0;
            if(skin!=0)foreach(var v in m.m_Skin){
              double sum=0;
              for(int j=0;j<v.weight.Length;j++){
                double w=v.weight[j];int index=v.boneIndex[j];sum+=w;
                if(double.IsNaN(w)||double.IsInfinity(w)||w<0||(w>0&&(index<0||index>=bind)))invalid++;
              }
              if(Math.Abs(1-sum)>0.00001)irregular++;
            }
            int stride=m.m_IndexFormat==1?4:2;
            int badIndices=0;
            foreach(var sm in m.m_SubMeshes){
              if((long)sm.firstByte+(long)sm.indexCount*stride>m.m_IndexBuffer.Length){errors.Add("Index buffer overrun in "+id);break;}
              if(sm.topology!=0){warnings.Add("Non-triangle mesh topology "+sm.topology+" on "+id);continue;}
              if(sm.indexCount%3!=0)errors.Add("Incomplete triangle in "+id);
              for(int j=0;j<sm.indexCount;j++){
                int offset=checked((int)sm.firstByte+j*stride);
                uint idx=stride==4?BitConverter.ToUInt32(m.m_IndexBuffer,offset):BitConverter.ToUInt16(m.m_IndexBuffer,offset);
                if((long)idx+sm.baseVertex>=vertices)badIndices++;
              }
            }
            if(badIndices!=0)errors.Add("Out-of-range triangle indices in "+id+": "+badIndices);
            if(skin!=0&&skin!=vertices)errors.Add("Skin count and vertex count differ in "+id);
            if(vertices==0||faces==0)warnings.Add("Empty mesh "+id);
            if(invalid!=0)errors.Add("Invalid skin indices or weights in "+id);
            if(irregular!=0)warnings.Add("Non-unit skin sums in "+id+": "+irregular);
            meshes.Add(new{id=id,name=m.m_Name,vertices=vertices,faces=faces,submeshes=m.m_SubMeshes.Count,skin=skin,bindposes=bind,invalidInfluences=invalid,irregularWeightSums=irregular,invalidIndices=badIndices,
              vertexHash=Digest(m.m_VertexData.m_DataSize),indexHash=Digest(m.m_IndexBuffer),skinHash=SkinDigest(m),
              submeshInfo=details?m.m_SubMeshes.Select(x=>new{topology=x.topology,firstByte=x.firstByte,indexCount=x.indexCount,baseVertex=x.baseVertex}).ToArray():null});
          } else if(cls==UnityClassID.MonoBehaviour) {
            var mb=(MonoBehaviour)ed.LoadWhenNeeded(i);
            var t=mb.Parser.type;
            var scriptRef=mb.m_MonoScript;
            string kind;
            if(scriptRef.m_FileID!=0||!scripts.TryGetValue(scriptRef.m_PathID,out kind))kind=t.ClassName;
            var refs=Pointers(t,"",new List<RefInfo>());
            int missing=refs.Count(p=>p.file==0&&p.id!=0&&!idset.Contains(p.id));
            if(missing!=0)errors.Add("Unresolved local references on "+kind+" "+id+": "+missing);
            monos.Add(new{id=id,gameObject=mb.m_GameObject.m_PathID,type=kind,scriptId=scriptRef.m_PathID,scriptFile=scriptRef.m_FileID,enabled=mb.m_Enabled,refs=details?refs:null});
          } else if(cls==UnityClassID.Material) {
            var m=(Material)ed.LoadWhenNeeded(i);
            var tex=m.m_SavedProperties.m_TexEnvs;
            if(tex.Any(p=>p.Value.m_Texture.m_FileID==0&&p.Value.m_Texture.m_PathID!=0&&!idset.Contains(p.Value.m_Texture.m_PathID)))errors.Add("Unresolved local texture on material "+id);
            materials.Add(new{id=id,name=m.m_Name,shader=m.m_Shader.m_PathID,file=m.m_Shader.m_FileID,
              textures=details?tex.Select(p=>new{slot=p.Key.name,id=p.Value.m_Texture.m_PathID,file=p.Value.m_Texture.m_FileID}).ToArray():null});
          } else if(cls==UnityClassID.Texture2D){
            var t=(Texture2D)ed.LoadWhenNeeded(i);
            images.Add(new{id=id,name=t.m_Name,width=t.m_Width,height=t.m_Height,format=t.m_TextureFormat.ToString(),bytes=t.image_data==null?0:t.image_data.Length,imageHash=Digest(t.image_data)});
          }
        }catch(Exception ex) {errors.Add(cls+" "+id+": "+ex.GetBaseException().Message);}
      }
      if(details){
        for(int i=0;i<count;i++)if(c.Components[i].classID()==UnityClassID.Transform)ed.LoadWhenNeeded(i);
        for(int i=0;i<count;i++){
          var t=c.Components[i] as Transform;
          if(t==null)continue;
          object parent=t.Parent;
          var p=parent as Transform;var tr=t.m_LocalPosition;var rt=t.m_LocalRotation;var sc=t.m_LocalScale;
          transforms.Add(new{id=t.pathID,gameObject=t.m_GameObject.m_PathID,parent=p==null?0:p.pathID,position=new[]{tr.X,tr.Y,tr.Z},rotation=new[]{rt.X,rt.Y,rt.Z,rt.W},scale=new[]{sc.X,sc.Y,sc.Z}});
        }
      }
    }
    Require(sha==Hash(path),"Input changed while being inspected");
    faults.AddRange(errors);
    return new{path=path,sha256=sha,cabinet=cab,cabinetCount=cabinetCount,bundleName=bundleName,mainAsset=mainAsset,preloadCount=preloadCount,
      assetCount=count,matches=matched,gameObjects=details?objects:null,transforms=details?transforms:null,scripts=scriptDetails,meshFilters=meshFilters,types=byType,containers=containers,renderers=renderers,meshes=meshes,monos=monos,materials=materials,textures=images,assets=assets,warnings=warnings};
  }
  static object CopySave(string src,string dst) {
    src=Path.GetFullPath(src);dst=Path.GetFullPath(dst);
    Require(File.Exists(src),"Input missing");
    Require(!File.Exists(dst)&&!Directory.Exists(dst),"Destination exists");
    var dir=Path.GetDirectoryName(dst);
    Require(Directory.Exists(dir),"Create the destination directory first");
    Require(!File.Exists(Path.Combine(dir,"$$"+Path.GetFileName(dst))),"Staging file already exists");
    foreach(var suffix in new[]{".resS",".resource",".assets.resS"})Require(!File.Exists(dst+suffix),"Resource sidecar exists: "+suffix);
    Require(dst.IndexOf(@"\abdata\",StringComparison.OrdinalIgnoreCase)>=0,"Use an empty output path inside abdata, e.g. out/abdata/chara/new.unity3d");
    string sha=Hash(src);
    var newName="CAB-"+Guid.NewGuid().ToString("N");
    using(var ed=new Unity3dEditor(new UnityParser(src))) {
      ed.RenameCabinet(0,newName);
      ed.SaveUnity3d(dst,true,".unit-y3d",false,false,-1,0,0);
    }
    Require(sha==Hash(src),"Input changed");
    Require(File.Exists(dst),"Save did not produce output");
    using(var ed=new Unity3dEditor(new UnityParser(dst)))Require(ed.Parser.Name==newName,"CAB readback mismatch");
    return new{source=src,sourceHash=sha,readback=Inspect(dst,false)};
  }
  static void WalkFrames(ImportedFrame frame,List<string> names) {
    names.Add(frame.Name);
    foreach(var child in frame)WalkFrames(child,names);
  }
  static object ImportedSubmeshInfo(ImportedSubmesh s,int bones){
    int invalid=0,skinned=0,nonUnit=0,missingUV=0,invalidTangents=0,nonOrthogonal=0;
    double worst=0;
    foreach(var v in s.VertexList){
      if(v.UV==null||v.UV.Length<2)missingUV++;
      var t=v.Tangent;var n=v.Normal;
      double length=Math.Sqrt(t.X*t.X+t.Y*t.Y+t.Z*t.Z);
      if(double.IsNaN(length)||double.IsInfinity(length)||length<0.00001)invalidTangents++;
      else if(Math.Abs(n.X*t.X+n.Y*t.Y+n.Z*t.Z)/length>0.001)nonOrthogonal++;
      if(v.Weights==null)continue;
      double sum=0;
      for(int i=0;i<v.Weights.Length;i++){
        var w=v.Weights[i];
        if(float.IsNaN(w)||float.IsInfinity(w)||w<0)invalid++;
        if(w<=0)continue;
        if(v.BoneIndices==null||v.BoneIndices.Length<=i||v.BoneIndices[i]>=bones)invalid++;
        sum+=w;
      }
      if(sum>0){skinned++;worst=Math.Max(worst,Math.Abs(sum-1));if(Math.Abs(sum-1)>0.00001)nonUnit++;}
    }
    return new{material=s.Material,vertices=s.VertexList.Count,faces=s.FaceList.Count,
      skinned=skinned,invalidInfluences=invalid,irregularWeightSums=nonUnit,maxWeightError=worst,
      missingUV=missingUV,invalidTangents=invalidTangents,nonOrthogonalTangents=nonOrthogonal};
  }
  static object Imported(IImported m) {
    Require(m!=null,"No imported model");
    var names=new List<string>();
    if(m.FrameList!=null)foreach(var frame in m.FrameList)WalkFrames(frame,names);
    return new{rootFrames=m.FrameList==null?0:m.FrameList.Count,frameCount=names.Count,frameNames=names,
      materials=m.MaterialList==null?0:m.MaterialList.Count,textures=m.TextureList==null?0:m.TextureList.Count,
      textureInfo=m.TextureList==null?null:m.TextureList.Select(x=>new{name=x.Name,sha256=Digest(x.Data),bytes=x.Data==null?0:x.Data.Length}).ToArray(),
      animations=m.AnimationList==null?0:m.AnimationList.Count,morphs=m.MorphList==null?0:m.MorphList.Count,
      meshes=(m.MeshList??new List<ImportedMesh>()).Select(x=>new{name=x.Name,bones=x.BoneList==null?0:x.BoneList.Count,
        boneNames=x.BoneList==null?null:x.BoneList.Select(b=>b.Name).ToArray(),
        submeshes=(x.SubmeshList??new List<ImportedSubmesh>()).Select(s=>ImportedSubmeshInfo(s,x.BoneList==null?0:x.BoneList.Count)).ToArray()}).ToArray()};
  }
  static object FbxInfo(string path) {
    path=Path.GetFullPath(path);
    Require(File.Exists(path)&&Path.GetExtension(path).Equals(".fbx",StringComparison.OrdinalIgnoreCase),"Expected an FBX file");
    Load(false);
    string original=Hash(path);
    string command="imported = ImportFbx(path=\""+path+"\", averageNormals=False, negateQuaternionFlips=False, forceTypeSampled=False)";
    using(var stream=new MemoryStream(Encoding.UTF8.GetBytes(command)))script.RunScript(stream,"Agent FBX");
    var source=script.ScriptEnvironment.Variables["imported"] as IImported;
    var model=Imported(source);
    if((source.MeshList==null||source.MeshList.Count==0)&&(source.AnimationList==null||source.AnimationList.Count==0))faults.Add("No mesh or animation data imported");
    Require(Hash(path)==original,"FBX input changed");
    return new{path=path,sha256=original,model=model};
  }
  static object Run(string[] a) {
    Require(a.Length>0,"Usage: SB3Agent catalog | inspect bundle [--details] | copy-save input output | fbx-info model.fbx");
    switch(a[0]) {
      case "catalog":return Catalog(true);
      case "fbx-info":Require(a.Length==2,"fbx-info model.fbx");return FbxInfo(a[1]);
      case "inspect":{
        Require(a.Length>=2,"inspect file [--details] [--container name]...");
        var required=new List<string>();bool details=false;
        for(int i=2;i<a.Length;i++){
          if(a[i]=="--details")details=true;
          else if(a[i]=="--container"&&i+1<a.Length)required.Add(a[++i]);
          else throw new ArgumentException("Invalid inspect option "+a[i]);
        }
        return Inspect(a[1],details,required.ToArray());
      }
      case "copy-save":Require(a.Length==3,"copy-save input output");return CopySave(a[1],a[2]);
      default:throw new ArgumentException("Unknown action "+a[0]);
    }
  }
  [STAThread] public static int Main(string[] a) {
    Console.OutputEncoding=new UTF8Encoding(false);
    var stdout=Console.Out;
    var captured=new StringWriter(CultureInfo.InvariantCulture);
    Console.SetOut(captured);
    System.Threading.Thread.CurrentThread.CurrentCulture=CultureInfo.GetCultureInfo("en-US");
    Report.Log+=delegate(string msg){messages.Add(msg);};
    object result=null;string exception=null;
    try {
      if(a.Length>0&&(a[0]=="copy-save"||a[0]=="fbx-info")){
        var tmp=Path.Combine(home,"AgentTemp");
        Directory.CreateDirectory(tmp);
        Environment.SetEnvironmentVariable("TEMP",tmp);
        Environment.SetEnvironmentVariable("TMP",tmp);
      }
      result=Run(a);
    }
    catch(Exception ex){exception=ex.ToString();faults.Add(ex.GetBaseException().Message);}
    finally {
      if(script!=null)foreach(var x in script.ScriptEnvironment.Variables.Values.OfType<IDisposable>().Distinct().ToArray()){
        try{x.Dispose();}catch(Exception e){faults.Add(e.Message);}
      }
    }
    var data=new {schema="openkk.sb3agent.v1",ok=faults.Count==0,command=a.FirstOrDefault(),result=result,errors=faults,exception=exception,log=messages,console=captured.ToString()};
    stdout.WriteLine(json.Serialize(data));
    return faults.Count==0?0:1;
  }
}}
