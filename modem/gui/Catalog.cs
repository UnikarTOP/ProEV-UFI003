// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.IO;
using System.Net;
using System.Linq;
using System.Reflection;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.AccessControl;
using System.Security.Principal;

static class Catalog {
    // Update ID e4f17b1a-479b-4422-ba5f-7f46bfeac86a. Never accept a URL or INF from the caller.
    const string Url="https://catalog.s.download.windowsupdate.com/c/msdownload/update/driver/drvs/2017/03/fe241eb3-d71f-4f86-9143-c6935c203e12_fba473728483260906ba044af3c063e309e6259d.cab";
    const string Hash="e3c243aa922eadc3a690ce693c596d773802e7e76e8b767b7a58454114b8a6df";
    const int Size=12701462;
    [DllImport("newdev.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool UpdateDriverForPlugAndPlayDevices(IntPtr parent,string id,string inf,uint flags,out bool reboot);

    static string[] Lines(string resource) {
        using(var reader=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream(resource)))
            return reader.ReadToEnd().Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries);
    }
    static string Match(string kind,string hw) {
        foreach(string row in Lines("driverMap")){
            var a=row.Split('|');
            if(a[0]==kind && a[1]==hw)return a[2];
        }
        return null;
    }
    static bool Valid(string path,string expected){
        using(var f=File.OpenRead(path))
        using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(f)).Replace("-","").ToLowerInvariant()==expected;
    }
    static int Fetch(string cab){
        ServicePointManager.SecurityProtocol|=SecurityProtocolType.Tls12;
        for(int attempt=0;attempt<3;attempt++){
            try{
                var request=(HttpWebRequest)WebRequest.Create(Url);
                request.AllowAutoRedirect=false;
                request.Timeout=30000;
                request.ReadWriteTimeout=30000;
                using(var response=(HttpWebResponse)request.GetResponse()){
                    if(response.StatusCode!=HttpStatusCode.OK)return 30;
                    if(response.ContentLength>=0 && response.ContentLength!=Size)return 31;
                    using(var input=response.GetResponseStream())
                    using(var output=new FileStream(cab,FileMode.Create,FileAccess.Write,FileShare.None)){
                        byte[] buf=new byte[65536];
                        var timer=Stopwatch.StartNew();
                        int n;
                        while((n=input.Read(buf,0,buf.Length))>0){
                            if(timer.Elapsed.TotalSeconds>180)return 30;
                            if(output.Length+n>Size)return 31;
                            output.Write(buf,0,n);
                        }
                        if(output.Length!=Size)continue;
                    }
                }
                return Valid(cab,Hash)?0:31;
            }catch(WebException){if(attempt==2)return 30;}
             catch(IOException){if(attempt==2)return 30;}
        }
        return 30;
    }
    static int Unpack(string dir){
        string cab=Path.Combine(dir,"pkg.cab");
        int rc=Fetch(cab);
        if(rc!=0)return rc;
        var si=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"expand.exe"),"pkg.cab -F:* .");
        si.WorkingDirectory=dir;si.UseShellExecute=false;si.CreateNoWindow=true;
        using(var p=Process.Start(si)){
            if(!p.WaitForExit(60000)){p.Kill();p.WaitForExit();return 32;}
            if(p.ExitCode!=0)return 32;
        }
        string[] hashes=Lines("driverHashes");
        if(hashes.Length!=9)return 31;
        foreach(string line in hashes){
            string[] a=line.Split('|');
            if(!Valid(Path.Combine(dir,a[0]),a[1]))return 31;
        }
        return 0;
    }
    internal static int Run(string kind,string hw,Func<bool> missing,bool diagnostic){
        string inf=Match(kind,hw);
        if(inf==null)return 22;
        if(!diagnostic && !missing())return 21;
        var acl=new DirectorySecurity();
        acl.SetAccessRuleProtection(true,false);
        foreach(var sid in new[]{WindowsIdentity.GetCurrent().User,new SecurityIdentifier(WellKnownSidType.LocalSystemSid,null),new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid,null)})
            acl.AddAccessRule(new FileSystemAccessRule(sid,FileSystemRights.FullControl,InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
        string parent=diagnostic?Path.GetTempPath():Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"Temp");
        string dir=Path.Combine(parent,"ProEV-cab-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir,acl);
        try{
            int rc=Unpack(dir);
            if(rc!=0 || diagnostic)return rc;
            if(!missing())return 21;
            bool restart;
            // INSTALLFLAG_NONINTERACTIVE only. Windows enforces driver ranking and signatures.
            if(!UpdateDriverForPlugAndPlayDevices(IntPtr.Zero,hw,Path.Combine(dir,inf),4,out restart))
                return Marshal.GetLastWin32Error()==3010?3010:33;
            return restart?3010:0;
        }finally{
            try{Directory.Delete(dir,true);}catch(IOException){}catch(UnauthorizedAccessException){}
        }
    }
    internal static int Select(int result,Func<int> fallback){
        return result==22 || result==23?fallback():result;
    }
    internal static bool Test(){
        foreach(int rc in new[]{0,21,24,25,26,27,3010,1223})
            if(Select(rc,()=>99)!=rc)return false;
        return Select(22,()=>99)==99 && Select(23,()=>99)==99 &&
            Match("EDL",@"USB\VID_05C6&PID_9008")=="qcser.inf" &&
            Match("ADB",@"USB\VID_05C6&PID_9025&MI_01")=="android_winusb.inf" &&
            Match("NET",@"USB\VID_05C6&PID_3225&MI_00")=="RNDIS_60.inf" &&
            Match("NET",@"USB\VID_05C6&PID_9008")==null &&
            Run("EDL","unknown",()=>true,false)==22 &&
            Run("EDL",@"USB\VID_05C6&PID_9008",()=>false,false)==21;
    }
}
